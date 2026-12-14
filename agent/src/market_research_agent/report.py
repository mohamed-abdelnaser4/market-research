import re
from datetime import UTC, datetime
from urllib.parse import urlparse

from .state import Claim, Source, SubQuestion, Synthesis
from .util import strip_claim_refs

_CLAIM_GROUP = re.compile(r"\[(((?:cl|mem)-[a-z0-9-]+)(?:\s*[;,]?\s*(?:cl|mem)-[a-z0-9-]+)*)\]")
_MAX_CONTRADICTIONS = 3


def _ordered_sources(subquestions: list[SubQuestion], sources: list[Source]) -> list[Source]:
    ordered: list[Source] = []
    seen: set[str] = set()
    for subquestion in subquestions:
        for source in sorted(sources, key=lambda item: item["url"]):
            if source["subquestion_id"] == subquestion["id"] and source["url"] not in seen:
                seen.add(source["url"])
                ordered.append(source)
    for source in sorted(sources, key=lambda item: item["url"]):
        if source["url"] not in seen:
            seen.add(source["url"])
            ordered.append(source)
    return ordered


def _citation_maps(
    subquestions: list[SubQuestion], sources: list[Source], claims: list[Claim]
) -> tuple[list[Source], dict[str, int], dict[str, int], set[str]]:
    ordered = _ordered_sources(subquestions, sources)
    source_numbers = {source["url"]: index + 1 for index, source in enumerate(ordered)}
    claim_numbers: dict[str, int] = {}
    memory_claims: set[str] = set()
    for claim in claims:
        number = source_numbers.get(claim["source_url"])
        if number is None:
            continue
        claim_numbers[claim["id"]] = number
        if claim["from_memory"]:
            memory_claims.add(claim["id"])
    return ordered, source_numbers, claim_numbers, memory_claims


def _cite_text(text: str, claim_numbers: dict[str, int], memory_claims: set[str]) -> str:
    def replace_group(match: re.Match[str]) -> str:
        markers = []
        for claim_id in re.findall(r"(?:cl|mem)-[a-z0-9-]+", match.group(1)):
            number = claim_numbers.get(claim_id)
            if number is None:
                continue
            marker = f"[{number}]"
            if claim_id in memory_claims:
                marker += "†"
            if marker not in markers:
                markers.append(marker)
        return "".join(markers)

    cited = _CLAIM_GROUP.sub(replace_group, text)
    return strip_claim_refs(cited)


def assemble_report(
    *,
    idea: str,
    target_customer: str,
    geography: str,
    rounds_run: int,
    subquestions: list[SubQuestion],
    sources: list[Source],
    claims: list[Claim],
    syntheses: dict[str, Synthesis],
    followups: list[str],
) -> str:
    ordered, _, claim_numbers, memory_claims = _citation_maps(subquestions, sources, claims)
    lines = ["# Market research report", "", f"**Idea:** {idea}"]
    if target_customer:
        lines.append(f"**Target customer:** {target_customer}")
    if geography:
        lines.append(f"**Geography:** {geography}")
    lines.extend(
        [
            (f"**Generated:** {datetime.now(UTC).date().isoformat()} **Rounds run:** {rounds_run}"),
            "",
        ]
    )

    all_contradictions: list[dict[str, str]] = []
    for index, subquestion in enumerate(subquestions, start=1):
        synthesis = syntheses.get(subquestion["id"])
        lines.extend([f"## Sub-question {index}: {subquestion['text']}", ""])
        if synthesis is None:
            lines.extend(["No synthesis was produced for this sub-question.", ""])
            continue
        narrative = _cite_text(synthesis["narrative_with_citations"], claim_numbers, memory_claims)
        lines.extend([narrative, ""])
        all_contradictions.extend(synthesis["contradictions"])
        if synthesis["open_questions"]:
            lines.append("**Open questions**")
            lines.extend(f"- {question}" for question in synthesis["open_questions"])
            lines.append("")

    lines.extend(["## Contradictions", ""])
    if all_contradictions:
        for entry in all_contradictions:
            lines.append(
                f"- {entry.get('claim_a', '?')} vs {entry.get('claim_b', '?')}: "
                f"{entry.get('reason', 'conflicting evidence')}"
            )
    else:
        lines.append("No contradictions were detected across the collected claims.")
    lines.append("")

    if followups:
        lines.extend(["## Follow-up questions not pursued", ""])
        lines.extend(f"- {question}" for question in followups)
        lines.append("")

    lines.extend(["## Sources", ""])
    if ordered:
        for index, source in enumerate(ordered, start=1):
            retrieved = source["retrieved_at"][:10]
            note = f" - {source['note']}" if source["note"] else ""
            lines.append(
                f"{index}. {source['title']} - {source['url']} (retrieved {retrieved}){note}"
            )
    else:
        lines.append("No sources were retrieved.")
    lines.append("")

    if memory_claims:
        lines.extend(["† Recalled from memory. Re-verify claims older than 30 days.", ""])
    return "\n".join(lines).strip() + "\n"


def build_report_data(
    *,
    idea: str,
    target_customer: str,
    geography: str,
    rounds_run: int,
    subquestions: list[SubQuestion],
    sources: list[Source],
    claims: list[Claim],
    syntheses: dict[str, Synthesis],
    followups: list[str],
) -> dict:
    ordered, source_numbers, claim_numbers, memory_claims = _citation_maps(
        subquestions, sources, claims
    )
    excerpts: dict[int, list[str]] = {}
    for claim in claims:
        number = claim_numbers.get(claim["id"])
        if number is None or not claim["excerpt"]:
            continue
        bucket = excerpts.setdefault(number, [])
        if claim["excerpt"] not in bucket:
            bucket.append(claim["excerpt"])

    sections = []
    for subquestion in subquestions:
        synthesis = syntheses.get(subquestion["id"])
        if synthesis is None:
            continue
        contradictions = []
        seen_pairs: set[tuple[int, int]] = set()
        for entry in synthesis["contradictions"]:
            number_a = claim_numbers.get(entry.get("claim_a", ""), 0)
            number_b = claim_numbers.get(entry.get("claim_b", ""), 0)
            pair = tuple(sorted((number_a, number_b)))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            contradictions.append(
                {
                    "claim_a": entry.get("claim_a", ""),
                    "claim_b": entry.get("claim_b", ""),
                    "number_a": number_a,
                    "number_b": number_b,
                    "reason": strip_claim_refs(entry.get("reason", "conflicting evidence")),
                }
            )
            if len(contradictions) >= _MAX_CONTRADICTIONS:
                break
        sections.append(
            {
                "id": subquestion["id"],
                "rubric_area": subquestion["rubric_area"],
                "question": subquestion["text"],
                "narrative": _cite_text(
                    synthesis["narrative_with_citations"], claim_numbers, memory_claims
                ),
                "contradictions": contradictions,
                "open_questions": [
                    strip_claim_refs(question) for question in synthesis["open_questions"]
                ],
            }
        )

    source_items = []
    for index, source in enumerate(ordered, start=1):
        parsed = urlparse(source["url"])
        source_items.append(
            {
                "number": index,
                "title": source["title"],
                "url": source["url"],
                "label": f"{parsed.netloc}{parsed.path}".rstrip("/"),
                "domain": parsed.netloc,
                "retrieved_at": source["retrieved_at"],
                "excerpts": excerpts.get(index, []),
            }
        )

    return {
        "idea": idea,
        "target_customer": target_customer,
        "geography": geography,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "rounds": rounds_run,
        "sections": sections,
        "not_pursued": [strip_claim_refs(followup) for followup in followups],
        "sources": source_items,
        "cited_source_numbers": sorted(source_numbers.values()),
    }
