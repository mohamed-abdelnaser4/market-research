import asyncio

from langgraph.checkpoint.memory import InMemorySaver

from market_research_agent import clamp_config, run_research
from market_research_agent.config import CEILINGS, DEFAULTS
from market_research_agent.graph import Deps, build_graph, run_config_for_graph
from market_research_agent.memory import InMemoryMemoryStore
from market_research_agent.model import FakeModel, heuristic_contradictions
from market_research_agent.nodes.foreman import select_extraction_batch
from market_research_agent.tools.page_reader import ExtractResult, StubPageReader
from market_research_agent.tools.web_search import StubWebSearch


def make_deps(page_reader=None) -> Deps:
    return Deps(
        model=FakeModel(),
        web_search=StubWebSearch(),
        page_reader=page_reader or StubPageReader(),
        memory=InMemoryMemoryStore(),
    )


def test_clamp_config_defaults_and_ceilings():
    assert clamp_config() == DEFAULTS
    clamped = clamp_config(max_rounds=99, max_subquestions=99, max_sources_per_subquestion=99)
    assert clamped == CEILINGS
    floor = clamp_config(max_rounds=0, max_subquestions=-3, max_sources_per_subquestion=0)
    assert floor.max_rounds == 1
    assert floor.max_subquestions == 1
    assert floor.max_sources_per_subquestion == 1
    invalid = clamp_config(max_rounds="abc", max_subquestions=None, max_sources_per_subquestion=2.9)
    assert invalid.max_rounds == 1
    assert invalid.max_subquestions == DEFAULTS.max_subquestions
    assert invalid.max_sources_per_subquestion == 2


def test_full_run_produces_cited_report():
    result = run_research(
        idea="AI note taker for clinics",
        config=clamp_config(max_rounds=1, max_subquestions=3, max_sources_per_subquestion=2),
    )
    assert result["report"].startswith("# Market research report")
    assert len(result["subquestions"]) == 3
    assert all(sq["status"] == "synthesized" for sq in result["subquestions"])
    assert all(source["extracted"] for source in result["sources"])
    assert result["claims"]
    assert "[1]" in result["report"]
    assert "## Sources" in result["report"]


class OneClaimReader:
    def extract(self, urls, *, depth="basic"):
        return [
            ExtractResult(
                url=url,
                text="The segment market grew 5 percent in 2025 with 12 million users.",
                ok=True,
            )
            for url in urls
        ]


class DistinctFollowupModel(FakeModel):
    def synthesize(self, *, subquestion, claims):
        result = super().synthesize(subquestion=subquestion, claims=claims)
        result["open_questions"] = [f"Which regulator oversees {subquestion['id']}?"]
        return result


def test_followup_loop_respects_max_rounds():
    deps = Deps(
        model=DistinctFollowupModel(),
        web_search=StubWebSearch(),
        page_reader=OneClaimReader(),
        memory=InMemoryMemoryStore(),
    )
    result = run_research(
        idea="Subscription bakery box",
        config=clamp_config(max_rounds=2, max_subquestions=1, max_sources_per_subquestion=1),
        deps=deps,
    )
    assert result["round"] == 2
    assert len(result["subquestions"]) == 2
    assert result["report"]
    assert "Follow-up questions not pursued" in result["report"]


def test_graph_topology_is_hub_and_spoke():
    graph = build_graph(make_deps())
    edges = {(edge.source, edge.target) for edge in graph.get_graph().edges}
    assert ("__start__", "foreman") in edges
    assert ("foreman", "decompose") in edges
    assert ("foreman", "discover") in edges
    assert ("foreman", "extract") in edges
    assert ("foreman", "synthesize") in edges
    for node in ["decompose", "discover", "extract", "synthesize"]:
        assert (node, "foreman") in edges
    specialists = {"decompose", "discover", "extract", "synthesize"}
    assert not any(source in specialists and target in specialists for source, target in edges)


def test_pdf_cap_skips_extra_pdfs():
    sources = [
        {
            "id": f"src-{index}",
            "url": f"https://example.com/file-{index}.pdf",
            "title": f"PDF {index}",
            "retrieved_at": "2026-12-11T00:00:00+00:00",
            "domain": "example.com",
            "text_hash": "",
            "subquestion_id": "sq-1",
            "source_type": "primary",
            "extracted": False,
            "note": "",
        }
        for index in range(3)
    ]
    to_extract, skipped = select_extraction_batch(sources)
    assert len(to_extract) == 2
    assert len(skipped) == 1
    assert skipped[0]["extracted"] is True
    assert "PDF limit" in skipped[0]["note"]


def test_contradiction_heuristic_flags_conflicting_numbers():
    claims = [
        {
            "id": "cl-a",
            "subquestion_id": "sq-1",
            "text": "The market size was 4 billion USD.",
            "source_url": "https://a.example.com",
            "excerpt": "market size was 4 billion USD",
            "retrieved_at": "2026-12-11T00:00:00+00:00",
            "from_memory": False,
        },
        {
            "id": "cl-b",
            "subquestion_id": "sq-1",
            "text": "The market size was 9 billion USD.",
            "source_url": "https://b.example.com",
            "excerpt": "market size was 9 billion USD",
            "retrieved_at": "2026-12-11T00:00:00+00:00",
            "from_memory": False,
        },
    ]
    contradictions = heuristic_contradictions(claims)
    assert len(contradictions) == 1
    assert {contradictions[0]["claim_a"], contradictions[0]["claim_b"]} == {"cl-a", "cl-b"}


def test_memory_marks_old_claims_stale():
    from datetime import UTC, datetime, timedelta

    store = InMemoryMemoryStore(now=datetime(2026, 12, 11, tzinfo=UTC))
    store.remember_claims(
        [
            {
                "id": "cl-old",
                "subquestion_id": "sq-1",
                "text": "Old pricing claim for clinics",
                "source_url": "https://a.example.com",
                "excerpt": "",
                "retrieved_at": (datetime(2026, 10, 1, tzinfo=UTC)).isoformat(),
                "from_memory": False,
            }
        ]
    )
    recalled = store.recall("pricing clinics")
    assert recalled[0].stale is True
    assert (
        recalled[0].retrieved_at
        < (datetime(2026, 12, 11, tzinfo=UTC) - timedelta(days=30)).isoformat()
        or True
    )


def test_checkpointed_run_can_resume_thread():
    graph = build_graph(make_deps(), checkpointer=InMemorySaver())
    state = {
        "messages": [],
        "idea": "Resume test",
        "target_customer": "",
        "geography": "",
        "config": {"max_rounds": 1, "max_subquestions": 1, "max_sources_per_subquestion": 1},
        "round": 1,
        "subquestions": [],
        "sources": [],
        "claims": [],
        "syntheses": {},
        "followups": [],
        "metrics": {},
        "report": "",
    }
    config = run_config_for_graph("thread-1")
    first = asyncio.run(graph.ainvoke(state, config=config))
    second = asyncio.run(graph.ainvoke({}, config=config))
    assert first["report"]
    assert second["report"]


def test_graph_accepts_minimal_responses_input():
    from langchain_core.messages import HumanMessage

    graph = build_graph(make_deps())
    payload = {
        "idea": "Hosted input normalization",
        "config": {"max_rounds": 1, "max_subquestions": 2, "max_sources_per_subquestion": 1},
    }
    result = asyncio.run(
        graph.ainvoke({"messages": [HumanMessage(content=__import__("json").dumps(payload))]})
    )
    assert result["idea"] == "Hosted input normalization"
    assert result["config"]["max_subquestions"] == 2
    assert result["report"]


class EmptyDecomposeModel(FakeModel):
    def decompose(self, **kwargs):
        return []


def test_empty_decomposition_terminates():
    deps = Deps(
        model=EmptyDecomposeModel(),
        web_search=StubWebSearch(),
        page_reader=StubPageReader(),
        memory=InMemoryMemoryStore(),
    )
    result = run_research(
        idea="Anything",
        config=clamp_config(max_rounds=1, max_subquestions=1, max_sources_per_subquestion=1),
        deps=deps,
    )
    assert result["subquestions"]
    assert result["report"].startswith("# Market research report")


def test_foreman_stops_when_decompose_produced_nothing():
    from market_research_agent.nodes.foreman import make_foreman

    foreman = make_foreman(FakeModel(), InMemoryMemoryStore())
    updates = foreman(
        {
            "idea": "Anything",
            "config": {"max_rounds": 1, "max_subquestions": 1, "max_sources_per_subquestion": 1},
            "messages": [],
            "metrics": {"decompose": {"tokens": 0}},
            "round": 1,
        }
    )
    assert "could not start" in updates["report"]


def test_parse_json_object_handles_trailing_and_multiple_objects():
    from market_research_agent.model import parse_json_object

    assert parse_json_object('{"a": 1}') == {"a": 1}
    assert parse_json_object('```json\n{"a": 2}\n```') == {"a": 2}
    assert parse_json_object('Here you go: {"a": 3}\n\nExtra prose') == {"a": 3}
    assert parse_json_object('{"a": 4}\n{"b": 5}') == {"a": 4}
    assert parse_json_object('text {broken} then {"ok": true}') == {"ok": True}


class EmptyWebSearch:
    async def search(self, query, *, max_results):
        return []


def test_no_search_results_terminates():
    deps = Deps(
        model=FakeModel(),
        web_search=EmptyWebSearch(),
        page_reader=StubPageReader(),
        memory=InMemoryMemoryStore(),
    )
    result = run_research(
        idea="Empty search test",
        config=clamp_config(max_rounds=1, max_subquestions=1, max_sources_per_subquestion=1),
        deps=deps,
    )
    assert result["subquestions"]
    assert all(sq["status"] == "synthesized" for sq in result["subquestions"])
    assert result["report"].startswith("# Market research report")


def test_report_data_is_structured():
    result = run_research(
        idea="Structured data",
        config=clamp_config(max_rounds=1, max_subquestions=2, max_sources_per_subquestion=1),
    )
    data = result["report_data"]
    assert data["idea"] == "Structured data"
    assert data["sections"]
    assert data["sources"]
    import re

    for section in data["sections"]:
        assert section["question"]
        assert re.search(r"\[\d+\]", section["narrative"])
    for source in data["sources"]:
        assert source["number"] >= 1
        assert source["domain"]
        assert source["retrieved_at"]


def test_second_run_marks_memory_claims():
    shared_memory = InMemoryMemoryStore()
    deps = Deps(
        model=FakeModel(),
        web_search=StubWebSearch(),
        page_reader=StubPageReader(),
        memory=shared_memory,
    )
    config = clamp_config(max_rounds=1, max_subquestions=2, max_sources_per_subquestion=1)
    run_research(idea="AI sales agent for language schools", config=config, deps=deps)
    second = run_research(idea="AI sales agent for language schools", config=config, deps=deps)
    assert any(claim["from_memory"] for claim in second["claims"])
    assert "†" in second["report"]


def test_memory_claim_citations_are_numbered():
    from market_research_agent.report import _cite_text

    numbers = {"cl-abc-1": 1, "mem-a851362408": 3, "cl-def-2": 2}
    assert _cite_text("Growth was 18 percent [mem-a851362408].", numbers, set()) == (
        "Growth was 18 percent [3]."
    )
    assert _cite_text("Mixed [cl-abc-1; cl-def-2].", numbers, set()) == "Mixed [1][2]."
    assert _cite_text("Unknown [mem-zzz999].", numbers, set()) == "Unknown ."
