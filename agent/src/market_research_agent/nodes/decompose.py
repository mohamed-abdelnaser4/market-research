import time

from langchain_core.messages import AIMessage

from ..memory import MemoryStore
from ..model import Model
from ..state import ResearchState, SubQuestion
from ..util import STATUS_MARKER, node_metrics, with_marker


def make_decompose(model: Model, memory: MemoryStore):
    def decompose(state: ResearchState) -> dict:
        started = time.perf_counter()
        config = state["config"]
        idea = state["idea"]
        recalled = memory.recall(idea, limit=5, scope=state.get("memory_scope"))
        memory_claims = [
            f"{item.text} (retrieved {item.retrieved_at[:10]}{', stale' if item.stale else ''})"
            for item in recalled
            if item.kind == "claim"
        ]
        pairs = model.decompose(
            idea=idea,
            target_customer=state.get("target_customer", ""),
            geography=state.get("geography", ""),
            max_subquestions=config["max_subquestions"],
            memory_claims=memory_claims,
        )
        if not pairs:
            pairs = [
                (
                    "customer_problem",
                    f"What evidence shows the customer problem is real and painful for {idea}?",
                )
            ]
        subquestions: list[SubQuestion] = [
            {
                "id": f"sq-{index + 1}",
                "text": text,
                "rubric_area": area,
                "status": "new",
                "discovery_attempts": 0,
            }
            for index, (area, text) in enumerate(pairs[: config["max_subquestions"]])
        ]
        return {
            "subquestions": subquestions,
            "messages": [
                AIMessage(
                    content=with_marker(
                        f"Decomposed the idea into {len(subquestions)} sub-questions.",
                        STATUS_MARKER,
                        {"node": "decompose", "round": 1, "subquestions": subquestions},
                    )
                )
            ],
            "metrics": node_metrics("decompose", started, tokens=0),
        }

    return decompose
