from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


def merge_by_id(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = {item["id"]: item for item in left}
    for item in right:
        merged[item["id"]] = item
    return list(merged.values())


def merge_dict(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    return {**left, **right}


def merge_metrics(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    merged = dict(left)
    for name, values in right.items():
        if name in merged and isinstance(merged[name], dict) and isinstance(values, dict):
            combined = dict(merged[name])
            for key, value in values.items():
                current = combined.get(key)
                if isinstance(current, (int, float)) and isinstance(value, (int, float)):
                    combined[key] = current + value
                else:
                    combined[key] = value
            merged[name] = combined
        else:
            merged[name] = values
    return merged


class SubQuestion(TypedDict):
    id: str
    text: str
    rubric_area: str
    status: str
    discovery_attempts: int


class Source(TypedDict):
    id: str
    url: str
    title: str
    retrieved_at: str
    domain: str
    text_hash: str
    subquestion_id: str
    source_type: str
    extracted: bool
    note: str


class Claim(TypedDict):
    id: str
    subquestion_id: str
    text: str
    source_url: str
    excerpt: str
    retrieved_at: str
    from_memory: bool


class Synthesis(TypedDict):
    narrative_with_citations: str
    contradictions: list[dict[str, str]]
    open_questions: list[str]


class ResearchState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    idea: str
    target_customer: str
    geography: str
    memory_scope: str
    config: dict[str, int]
    round: int
    subquestions: Annotated[list[SubQuestion], merge_by_id]
    sources: Annotated[list[Source], merge_by_id]
    claims: Annotated[list[Claim], merge_by_id]
    syntheses: Annotated[dict[str, Synthesis], merge_dict]
    followups: list[str]
    metrics: Annotated[dict[str, Any], merge_metrics]
    report: str
    report_data: dict[str, Any]


class DiscoverInput(TypedDict):
    subquestion: SubQuestion
    idea: str
    target_customer: str
    geography: str
    memory_scope: str
    config: dict[str, int]
    round: int


class ExtractInput(TypedDict):
    source: Source
    config: dict[str, int]
