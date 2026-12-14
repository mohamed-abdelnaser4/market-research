import json
import logging
import re
import time
from urllib.parse import urlparse

from langchain_core.messages import AIMessage
from langgraph.graph import END
from langgraph.types import Send

from ..config import MAX_PDFS_PER_RUN, clamp_config, config_to_dict
from ..memory import MemoryStore
from ..model import Model
from ..report import assemble_report, build_report_data
from ..state import ResearchState, Source
from ..util import REPORT_MARKER, STATUS_MARKER, node_metrics, with_marker
from .synthesize import subquestion_progress

logger = logging.getLogger(__name__)


def _parse_payload(text: str) -> dict:
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def normalize_state(state: ResearchState) -> dict:
    updates: dict = {}
    payload: dict = {}
    if not state.get("idea"):
        idea = ""
        for message in reversed(state.get("messages", [])):
            content = getattr(message, "content", "")
            if isinstance(content, str) and content.strip():
                idea = content.strip()
                break
        payload = _parse_payload(idea)
        if payload.get("idea"):
            idea = str(payload["idea"]).strip()
        updates["idea"] = idea
    if "target_customer" not in state:
        updates["target_customer"] = str(payload.get("target_customer", ""))
    if "geography" not in state:
        updates["geography"] = str(payload.get("geography", ""))
    if "memory_scope" not in state:
        updates["memory_scope"] = str(payload.get("memory_scope", ""))
    if "config" not in state:
        requested = payload.get("config") if isinstance(payload.get("config"), dict) else {}
        updates["config"] = config_to_dict(
            clamp_config(
                max_rounds=requested.get("max_rounds"),
                max_subquestions=requested.get("max_subquestions"),
                max_sources_per_subquestion=requested.get("max_sources_per_subquestion"),
            )
        )
    if "round" not in state:
        updates["round"] = 1
    return updates


def _is_pdf(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".pdf")


def _normalize_question(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def _fresh_followups(ranked: list[str], subquestions: list[dict]) -> list[str]:
    existing = [_normalize_question(subquestion["text"]) for subquestion in subquestions]
    fresh: list[str] = []
    for candidate in ranked:
        normalized = _normalize_question(candidate)
        if not normalized:
            continue
        if any(normalized == old or normalized in old or old in normalized for old in existing):
            continue
        fresh.append(candidate)
        existing.append(normalized)
    return fresh


def select_extraction_batch(
    sources: list[Source], max_pdfs: int = MAX_PDFS_PER_RUN
) -> tuple[list[Source], list[Source]]:
    already = sum(1 for source in sources if source["extracted"] and _is_pdf(source["url"]))
    pdfs = already
    to_extract: list[Source] = []
    skipped: list[Source] = []
    for source in sources:
        if source["extracted"]:
            continue
        if _is_pdf(source["url"]):
            if pdfs >= max_pdfs:
                skipped.append({**source, "extracted": True, "note": "skipped: per-run PDF limit"})
                continue
            pdfs += 1
        to_extract.append(source)
    return to_extract, skipped


def make_foreman(model: Model, memory: MemoryStore):
    def foreman(state: ResearchState) -> dict:
        started = time.perf_counter()
        updates: dict = normalize_state(state)
        subquestions = state.get("subquestions", [])
        sources = state.get("sources", [])
        syntheses = state.get("syntheses", {})
        claims = state.get("claims", [])
        config = state.get("config") or updates["config"]
        round_no = state.get("round", updates.get("round", 1))
        idea = state.get("idea") or updates.get("idea", "")

        status_updates = []
        for subquestion in subquestions:
            progress = subquestion_progress(subquestion, sources, syntheses)
            if subquestion["status"] != progress:
                status_updates.append({**subquestion, "status": progress})
        if status_updates:
            updates["subquestions"] = status_updates
            updates.setdefault("messages", []).append(
                AIMessage(
                    content=with_marker(
                        "Updated sub-question progress.",
                        STATUS_MARKER,
                        {
                            "node": "foreman",
                            "round": round_no,
                            "subquestions": status_updates,
                        },
                    )
                )
            )

        _, skipped = select_extraction_batch(sources)
        if skipped:
            updates["sources"] = skipped

        all_done = bool(subquestions) and all(
            subquestion_progress(subquestion, sources, syntheses) == "synthesized"
            for subquestion in subquestions
        )
        decomposition_ran = "decompose" in state.get("metrics", {})
        if not subquestions and decomposition_ran:
            updates["report"] = (
                "# Market research report\n\n"
                "The research run could not start because no sub-questions were produced. "
                "Try again with a more specific idea description.\n"
            )
            updates["report_data"] = build_report_data(
                idea=idea,
                target_customer=state.get("target_customer", ""),
                geography=state.get("geography", ""),
                rounds_run=round_no,
                subquestions=[],
                sources=[],
                claims=[],
                syntheses={},
                followups=[],
            )
            updates["messages"] = [
                AIMessage(content="No sub-questions were produced; stopping the run.")
            ]
            updates["metrics"] = node_metrics("foreman", started)
            return updates
        followups = state.get("followups", [])
        promoted = False
        if all_done and followups and round_no < config["max_rounds"]:
            ranked = _fresh_followups(
                model.rank_followups(followups=followups, limit=config["max_subquestions"]),
                subquestions,
            )
            if ranked:
                promoted = True
            new_subquestions = [
                {
                    "id": f"sq-r{round_no + 1}-{index + 1}",
                    "text": text,
                    "rubric_area": "followup",
                    "status": "new",
                    "discovery_attempts": 0,
                }
                for index, text in enumerate(ranked)
            ]
            if promoted:
                updates["subquestions"] = updates.get("subquestions", []) + new_subquestions
                updates["followups"] = []
                updates["round"] = round_no + 1
                updates.setdefault("messages", []).append(
                    AIMessage(
                        content=with_marker(
                            (
                                f"Starting round {round_no + 1} with "
                                f"{len(new_subquestions)} follow-up questions."
                            ),
                            STATUS_MARKER,
                            {
                                "node": "foreman",
                                "round": round_no + 1,
                                "subquestions": new_subquestions,
                            },
                        )
                    )
                )
        if all_done and not promoted:
            updates["report"] = assemble_report(
                idea=idea,
                target_customer=state.get("target_customer", ""),
                geography=state.get("geography", ""),
                rounds_run=round_no,
                subquestions=subquestions,
                sources=sources,
                claims=claims,
                syntheses=syntheses,
                followups=followups,
            )
            updates["report_data"] = build_report_data(
                idea=idea,
                target_customer=state.get("target_customer", ""),
                geography=state.get("geography", ""),
                rounds_run=round_no,
                subquestions=subquestions,
                sources=sources,
                claims=claims,
                syntheses=syntheses,
                followups=followups,
            )
            run_metrics = {
                **state.get("metrics", {}),
                **node_metrics("foreman", started),
            }
            logger.info(json.dumps({"event": "run_metrics", "metrics": run_metrics}))
            try:
                from opentelemetry import trace

                span = trace.get_current_span()
                if span.is_recording():
                    span.set_attribute("market_research.rounds", round_no)
                    span.set_attribute("market_research.claims", len(claims))
                    span.set_attribute("market_research.sources", len(sources))
                    span.set_attribute(
                        "market_research.tool_calls",
                        sum(int(entry.get("tool_calls", 0)) for entry in run_metrics.values()),
                    )
            except ImportError:
                pass
            updates.setdefault("messages", []).append(
                AIMessage(
                    content=with_marker(
                        "Final report assembled.",
                        REPORT_MARKER,
                        {
                            "report": updates["report"],
                            "data": updates["report_data"],
                            "metrics": run_metrics,
                        },
                    )
                )
            )
            memory.remember_claims(claims, scope=state.get("memory_scope"))
            memory.remember_report(
                idea=idea,
                summary=f"{len(subquestions)} sub-questions, {len(claims)} claims",
                scope=state.get("memory_scope"),
            )
            memory.remember_useful_sources(sources, scope=state.get("memory_scope"))
        updates["metrics"] = node_metrics("foreman", started)
        return updates

    return foreman


def route_from_foreman(state: ResearchState) -> str | list[Send]:
    if state.get("report"):
        return END
    subquestions = state.get("subquestions", [])
    if not subquestions:
        return "decompose"
    sources = state.get("sources", [])
    syntheses = state.get("syntheses", {})
    config = state.get("config") or config_to_dict(clamp_config())
    idea = state.get("idea", "")
    to_discover = [
        subquestion
        for subquestion in subquestions
        if subquestion_progress(subquestion, sources, syntheses) == "new"
    ]
    if to_discover:
        return [
            Send(
                "discover",
                {
                    "subquestion": subquestion,
                    "idea": idea,
                    "target_customer": state.get("target_customer", ""),
                    "geography": state.get("geography", ""),
                    "config": config,
                    "round": state.get("round", 1),
                },
            )
            for subquestion in to_discover
        ]
    to_extract, _ = select_extraction_batch(sources)
    if to_extract:
        return [
            Send("extract", {"source": source, "config": state["config"]}) for source in to_extract
        ]
    if any(
        subquestion_progress(subquestion, sources, syntheses) in ("extracted", "exhausted")
        for subquestion in subquestions
    ):
        return "synthesize"
    return END
