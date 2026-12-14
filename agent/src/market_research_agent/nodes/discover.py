import time
from urllib.parse import urlparse

from ..memory import MemoryStore
from ..model import stable_id
from ..state import DiscoverInput, Source
from ..tools.web_search import WebSearchTool
from ..util import node_metrics, now_iso


def make_discover(web_search: WebSearchTool, memory: MemoryStore):
    async def discover(state: DiscoverInput) -> dict:
        started = time.perf_counter()
        subquestion = state["subquestion"]
        config = state["config"]
        leads = await web_search.search(
            subquestion["text"], max_results=config["max_sources_per_subquestion"]
        )
        sources: list[Source] = []
        for lead in leads:
            domain = urlparse(lead.url).netloc
            if memory.is_unhelpful(domain):
                continue
            sources.append(
                {
                    "id": stable_id("src", f"{subquestion['id']}:{lead.url}"),
                    "url": lead.url,
                    "title": lead.title,
                    "retrieved_at": now_iso(),
                    "domain": domain,
                    "text_hash": "",
                    "subquestion_id": subquestion["id"],
                    "source_type": lead.source_type,
                    "extracted": False,
                    "note": "",
                }
            )
        return {
            "sources": sources,
            "subquestions": [
                {
                    **subquestion,
                    "discovery_attempts": subquestion.get("discovery_attempts", 0) + 1,
                }
            ],
            "metrics": node_metrics("discover", started, tool_calls=1, tokens=0),
        }

    return discover
