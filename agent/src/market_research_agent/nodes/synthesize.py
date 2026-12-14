import re
import time
from urllib.parse import urlparse

from langchain_core.messages import AIMessage

from ..memory import MemoryStore
from ..model import Model, heuristic_contradictions, stable_id
from ..state import Claim, ResearchState, Source, SubQuestion, Synthesis
from ..util import node_metrics, strip_claim_refs

_URL = re.compile(r"https?://[^\s)\]>,]+")


def _first_url(text: str) -> str:
    match = _URL.search(text)
    return match.group(0).rstrip(".,;") if match else ""


def _memory_claim(item, subquestion_id: str) -> tuple[Claim, Source] | None:
    url = _first_url(item.text) or item.source_url
    if not url:
        return None
    domain = urlparse(url).netloc
    claim: Claim = {
        "id": stable_id("mem", f"{subquestion_id}:{item.text}:{item.retrieved_at}"),
        "subquestion_id": subquestion_id,
        "text": item.text,
        "source_url": url,
        "excerpt": " ".join(item.text.split()[:25]),
        "retrieved_at": item.retrieved_at,
        "from_memory": True,
    }
    source: Source = {
        "id": stable_id("src", f"mem:{subquestion_id}:{url}"),
        "url": url,
        "title": domain or "Recalled source",
        "retrieved_at": item.retrieved_at,
        "domain": domain,
        "text_hash": "",
        "subquestion_id": subquestion_id,
        "source_type": "memory",
        "extracted": True,
        "note": "from memory",
    }
    return claim, source


def _dedupe_contradictions(entries: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    deduped = []
    for entry in entries:
        pair = tuple(sorted((entry.get("claim_a", ""), entry.get("claim_b", ""))))
        if pair in seen or not all(pair):
            continue
        seen.add(pair)
        deduped.append(entry)
    return deduped


def make_synthesize(model: Model, memory: MemoryStore):
    def synthesize(state: ResearchState) -> dict:
        started = time.perf_counter()
        claims = state.get("claims", [])
        existing = state.get("syntheses", {})
        syntheses: dict[str, Synthesis] = {}
        followups: list[str] = []
        memory_claims: list[Claim] = []
        memory_sources: list[Source] = []
        for subquestion in state.get("subquestions", []):
            if subquestion["id"] in existing or subquestion["id"] in syntheses:
                continue
            sub_claims: list[Claim] = [
                claim for claim in claims if claim["subquestion_id"] == subquestion["id"]
            ]
            recalled = memory.recall(subquestion["text"], limit=3, scope=state.get("memory_scope"))
            remembered: list[Claim] = []
            for item in recalled:
                pair = _memory_claim(item, subquestion["id"])
                if pair is None:
                    continue
                claim, source = pair
                if claim["id"] in {existing_claim["id"] for existing_claim in sub_claims}:
                    continue
                remembered.append(claim)
                memory_claims.append(claim)
                memory_sources.append(source)
            synthesis = model.synthesize(subquestion=subquestion, claims=sub_claims + remembered)
            contradictions = _dedupe_contradictions(
                heuristic_contradictions(sub_claims)
                + model.detect_contradictions(claims=sub_claims)
                + synthesis["contradictions"]
            )
            open_questions = [
                strip_claim_refs(question)
                for question in synthesis["open_questions"]
                if strip_claim_refs(question)
            ]
            syntheses[subquestion["id"]] = {
                "narrative_with_citations": synthesis["narrative_with_citations"],
                "contradictions": contradictions,
                "open_questions": open_questions,
            }
            followups.extend(open_questions)
        return {
            "syntheses": syntheses,
            "followups": followups,
            "claims": memory_claims,
            "sources": memory_sources,
            "messages": [AIMessage(content=f"Synthesized {len(syntheses)} sub-questions.")],
            "metrics": node_metrics("synthesize", started),
        }

    return synthesize


def subquestion_progress(
    subquestion: SubQuestion,
    sources: list[dict],
    syntheses: dict[str, Synthesis],
) -> str:
    if subquestion["id"] in syntheses:
        return "synthesized"
    sub_sources = [source for source in sources if source["subquestion_id"] == subquestion["id"]]
    if not sub_sources:
        if subquestion.get("discovery_attempts", 0) >= 1:
            return "exhausted"
        return "new"
    if not all(source["extracted"] for source in sub_sources):
        return "discovered"
    return "extracted"
