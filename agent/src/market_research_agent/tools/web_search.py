import hashlib
import os
import re
from dataclasses import dataclass
from typing import Protocol

MAX_SOURCES_PER_SUBQUESTION_CEILING = 5


@dataclass(frozen=True)
class SearchLead:
    title: str
    url: str
    snippet: str
    source_type: str


class WebSearchTool(Protocol):
    async def search(self, query: str, *, max_results: int) -> list[SearchLead]: ...


_STUB_CATALOG: list[SearchLead] = [
    SearchLead(
        title="Market analysis: category size and growth",
        url="https://research.example.com/market-size",
        snippet="Category revenue reached 4.2 billion USD in 2025 with 18 percent growth.",
        source_type="secondary",
    ),
    SearchLead(
        title="Competitor landscape report",
        url="https://research.example.com/competitors",
        snippet="Five funded competitors serve the same buyer, pricing between 20 and 200 USD per seat.",
        source_type="secondary",
    ),
    SearchLead(
        title="Customer pricing survey",
        url="https://research.example.com/pricing-survey",
        snippet="62 percent of surveyed teams already pay for a substitute tool.",
        source_type="primary",
    ),
    SearchLead(
        title="Regulatory guidance for the sector",
        url="https://regulator.example.gov/guidance",
        snippet="The regulator requires data processing agreements for customer data.",
        source_type="primary",
    ),
    SearchLead(
        title="Distribution channel benchmarks",
        url="https://research.example.com/channels",
        snippet="Acquisition cost through content marketing fell 12 percent last year.",
        source_type="secondary",
    ),
    SearchLead(
        title="Industry trend brief",
        url="https://research.example.com/trends",
        snippet="Adoption grew 24 percent year over year across mid-market buyers.",
        source_type="secondary",
    ),
    SearchLead(
        title="Customer problem interviews",
        url="https://research.example.com/interviews",
        snippet="Teams report spending 6 hours per week on the problem today.",
        source_type="primary",
    ),
]


class StubWebSearch:
    async def search(self, query: str, *, max_results: int) -> list[SearchLead]:
        limit = min(max_results, MAX_SOURCES_PER_SUBQUESTION_CEILING)
        lowered = query.lower()
        scored: list[tuple[int, SearchLead]] = []
        for lead in _STUB_CATALOG:
            score = sum(1 for word in lead.title.lower().split() if word in lowered)
            for keyword, title in [
                ("market", "market"),
                ("compet", "compet"),
                ("pric", "pricing"),
                ("regulat", "regulat"),
                ("channel", "channel"),
                ("trend", "trend"),
                ("problem", "problem"),
            ]:
                if keyword in lowered and title in lead.title.lower():
                    score += 2
            scored.append((score, lead))
        scored.sort(key=lambda item: (-item[0], item[1].url))
        ordered = [lead for _, lead in scored]
        offset = int(hashlib.sha1(query.encode("utf-8")).hexdigest()[:8], 16) % len(ordered)
        rotated = ordered[offset:] + ordered[:offset]
        return rotated[:limit]


_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_BARE_URL = re.compile(r"(?<!\()(https?://[^\s)\]>]+)")


def _content_text(content: object) -> str:
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            parts.append(str(block.get("text", "")))
        else:
            parts.append(str(getattr(block, "text", "") or ""))
    return "\n".join(part for part in parts if part)


def parse_search_result(content: object, max_results: int) -> list[SearchLead]:
    text = _content_text(content)
    leads: list[SearchLead] = []
    seen: set[str] = set()
    for title, url in _MARKDOWN_LINK.findall(text):
        if url in seen:
            continue
        seen.add(url)
        leads.append(
            SearchLead(
                title=title.strip() or url,
                url=url,
                snippet=text[:280].strip(),
                source_type="secondary",
            )
        )
        if len(leads) >= max_results:
            return leads
    for url in _BARE_URL.findall(text):
        cleaned = url.rstrip(".,;")
        if cleaned in seen:
            continue
        seen.add(cleaned)
        leads.append(
            SearchLead(
                title=cleaned, url=cleaned, snippet=text[:280].strip(), source_type="secondary"
            )
        )
        if len(leads) >= max_results:
            return leads
    return leads


class FoundryToolboxWebSearch:
    def __init__(self, toolbox_name: str | None = None) -> None:
        self.toolbox_name = toolbox_name or os.environ.get("TOOLBOX_NAME", "agent-tools")
        self._tools = None

    async def _load_tools(self):
        if self._tools is None:
            from langchain_azure_ai.tools import AzureAIProjectToolbox

            toolbox = AzureAIProjectToolbox(toolbox_name=self.toolbox_name)
            self._tools = await toolbox.get_tools()
        return self._tools

    async def search(self, query: str, *, max_results: int) -> list[SearchLead]:
        tools = await self._load_tools()
        if not tools:
            return []
        tool = next((item for item in tools if "web" in item.name.lower()), tools[0])
        result = await tool.ainvoke({"search_query": query})
        return parse_search_result(result, max_results)
