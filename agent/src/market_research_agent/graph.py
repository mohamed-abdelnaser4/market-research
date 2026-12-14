import asyncio
import os
from dataclasses import dataclass

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from .config import (
    FANOUT_CONCURRENCY,
    RECURSION_LIMIT,
    RunConfig,
    clamp_config,
    config_to_dict,
)
from .memory import FoundryMemoryStore, InMemoryMemoryStore, MemoryStore
from .model import Model, create_model
from .nodes.decompose import make_decompose
from .nodes.discover import make_discover
from .nodes.extract import make_extract
from .nodes.foreman import make_foreman, route_from_foreman
from .nodes.synthesize import make_synthesize
from .state import ResearchState
from .tools.page_reader import PageReader, StubPageReader, TavilyPageReader
from .tools.web_search import (
    FoundryToolboxWebSearch,
    StubWebSearch,
    WebSearchTool,
)


@dataclass
class Deps:
    model: Model
    web_search: WebSearchTool
    page_reader: PageReader
    memory: MemoryStore


def default_deps() -> Deps:
    model = create_model()
    if os.environ.get("MARKET_RESEARCH_WEB_SEARCH") == "foundry":
        web_search: WebSearchTool = FoundryToolboxWebSearch(
            os.environ.get("TOOLBOX_NAME", "agent-tools")
        )
    else:
        web_search = StubWebSearch()
    tavily_key = os.environ.get("TAVILY_API_KEY")
    if tavily_key and os.environ.get("MARKET_RESEARCH_TOOLS") == "tavily":
        page_reader: PageReader = TavilyPageReader(tavily_key)
    else:
        page_reader = StubPageReader()
    if os.environ.get("MARKET_RESEARCH_MEMORY") == "foundry":
        memory: MemoryStore = FoundryMemoryStore()
    else:
        memory = InMemoryMemoryStore()
    return Deps(
        model=model,
        web_search=web_search,
        page_reader=page_reader,
        memory=memory,
    )


def build_graph(deps: Deps | None = None, checkpointer: BaseCheckpointSaver | None = None):
    resolved = deps or default_deps()
    builder = StateGraph(ResearchState)
    builder.add_node("foreman", make_foreman(resolved.model, resolved.memory))
    builder.add_node("decompose", make_decompose(resolved.model, resolved.memory))
    builder.add_node("discover", make_discover(resolved.web_search, resolved.memory))
    builder.add_node("extract", make_extract(resolved.model, resolved.page_reader))
    builder.add_node("synthesize", make_synthesize(resolved.model, resolved.memory))
    builder.add_edge(START, "foreman")
    builder.add_conditional_edges(
        "foreman",
        route_from_foreman,
        ["decompose", "discover", "extract", "synthesize", END],
    )
    builder.add_edge("decompose", "foreman")
    builder.add_edge("discover", "foreman")
    builder.add_edge("extract", "foreman")
    builder.add_edge("synthesize", "foreman")
    return builder.compile(checkpointer=checkpointer)


def build_hosted_graph():
    from langchain_azure_ai.agents.hosting import FoundryCheckpointSaver

    return build_graph(checkpointer=FoundryCheckpointSaver())


def initial_state(
    *,
    idea: str,
    target_customer: str = "",
    geography: str = "",
    memory_scope: str = "",
    config: RunConfig | None = None,
) -> dict:
    run_config = config or clamp_config()
    return {
        "messages": [HumanMessage(content=idea)],
        "idea": idea,
        "target_customer": target_customer,
        "geography": geography,
        "memory_scope": memory_scope,
        "config": config_to_dict(run_config),
        "round": 1,
        "subquestions": [],
        "sources": [],
        "claims": [],
        "syntheses": {},
        "followups": [],
        "metrics": {},
        "report": "",
        "report_data": {},
    }


def run_config_for_graph(thread_id: str | None = None) -> dict:
    config: dict = {
        "recursion_limit": RECURSION_LIMIT,
        "max_concurrency": FANOUT_CONCURRENCY,
    }
    if thread_id:
        config["configurable"] = {"thread_id": thread_id}
    return config


def run_research(
    *,
    idea: str,
    target_customer: str = "",
    geography: str = "",
    memory_scope: str = "",
    config: RunConfig | None = None,
    deps: Deps | None = None,
    thread_id: str | None = None,
) -> dict:
    graph = build_graph(deps)
    return asyncio.run(
        graph.ainvoke(
            initial_state(
                idea=idea,
                target_customer=target_customer,
                geography=geography,
                memory_scope=memory_scope,
                config=config,
            ),
            config=run_config_for_graph(thread_id),
        )
    )
