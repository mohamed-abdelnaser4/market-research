import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol

from market_research_agent import (
    RunConfig,
    build_graph,
    initial_state,
    run_config_for_graph,
)
from market_research_agent.util import REPORT_MARKER, STATUS_MARKER, strip_markers

logger = logging.getLogger("market_research")


@dataclass(frozen=True)
class AgentRequest:
    idea: str
    target_customer: str = ""
    geography: str = ""
    memory_scope: str = ""
    config: RunConfig = field(default_factory=RunConfig)


@dataclass(frozen=True)
class AgentEvent:
    event: str
    data: dict


class AgentClient(Protocol):
    def stream(self, request: AgentRequest, run_id: str) -> AsyncIterator[AgentEvent]: ...


def _status_message(node: str, update: dict) -> str:
    messages = update.get("messages") or []
    if messages:
        content = strip_markers(str(getattr(messages[-1], "content", "") or ""))
        if content:
            return content
    if "subquestions" in update:
        return f"{node}: {len(update['subquestions'])} sub-question updates"
    if "sources" in update:
        return f"{node}: {len(update['sources'])} source updates"
    if "claims" in update:
        return f"{node}: {len(update['claims'])} claims"
    if "syntheses" in update:
        return f"{node}: {len(update['syntheses'])} syntheses"
    return f"{node} finished"


class LocalAgentClient:
    def __init__(self) -> None:
        self._graph = build_graph()

    async def stream(self, request: AgentRequest, run_id: str) -> AsyncIterator[AgentEvent]:
        state = initial_state(
            idea=request.idea,
            target_customer=request.target_customer,
            geography=request.geography,
            memory_scope=request.memory_scope,
            config=request.config,
        )
        report = ""
        report_data: dict = {}
        metrics: dict = {}
        async for chunk in self._graph.astream(
            state, config=run_config_for_graph(), stream_mode="updates"
        ):
            for node, update in chunk.items():
                if not isinstance(update, dict):
                    continue
                data: dict = {"node": node, "message": _status_message(node, update)}
                if update.get("round"):
                    data["round"] = update["round"]
                if update.get("subquestions"):
                    data["subquestions"] = [
                        {
                            "id": subquestion["id"],
                            "text": subquestion["text"],
                            "status": subquestion["status"],
                        }
                        for subquestion in update["subquestions"]
                    ]
                yield AgentEvent("status", data)
                if update.get("report"):
                    report = update["report"]
                if update.get("report_data"):
                    report_data = update["report_data"]
                for name, values in (update.get("metrics") or {}).items():
                    current = metrics.setdefault(name, {})
                    for key, value in values.items():
                        if isinstance(value, (int, float)) and isinstance(
                            current.get(key), (int, float)
                        ):
                            current[key] = current[key] + value
                        else:
                            current[key] = value
        if report:
            payload: dict = {"report": report}
            if report_data:
                payload["report_data"] = report_data
            if metrics:
                payload["metrics"] = metrics
            yield AgentEvent("report", payload)
        yield AgentEvent("done", {"run_id": run_id})


class FoundryAgentClient:
    def __init__(self, *, project_endpoint: str, agent_name: str) -> None:
        try:
            from azure.identity import DefaultAzureCredential
        except ImportError as error:
            raise RuntimeError(
                "Foundry mode needs azure-identity and azure-ai-projects. "
                "Use AGENT_MODE=local until the hosted agent is deployed."
            ) from error
        self.project_endpoint = project_endpoint.rstrip("/")
        self.agent_name = agent_name
        self._credential = DefaultAzureCredential()

    async def stream(self, request: AgentRequest, run_id: str) -> AsyncIterator[AgentEvent]:
        import httpx

        token = await asyncio.to_thread(self._credential.get_token, "https://ai.azure.com/.default")
        payload = {
            "input": json.dumps(
                {
                    "idea": request.idea,
                    "target_customer": request.target_customer,
                    "geography": request.geography,
                    "memory_scope": request.memory_scope,
                    "config": {
                        "max_rounds": request.config.max_rounds,
                        "max_subquestions": request.config.max_subquestions,
                        "max_sources_per_subquestion": request.config.max_sources_per_subquestion,
                    },
                }
            ),
            "stream": True,
            "store": True,
            "metadata": {"run_id": run_id},
        }
        url = (
            f"{self.project_endpoint}/agents/{self.agent_name}"
            "/endpoint/protocols/openai/responses?api-version=v1"
        )
        text_lines: list[str] = []
        pending = ""
        report_data: dict = {}
        report_text = ""
        report_metrics: dict = {}

        def consume(line: str) -> AgentEvent | None:
            nonlocal report_data, report_text, report_metrics
            if line.startswith(STATUS_MARKER):
                try:
                    return AgentEvent("status", json.loads(line[len(STATUS_MARKER) :]))
                except json.JSONDecodeError:
                    return None
            if line.startswith(REPORT_MARKER):
                try:
                    payload = json.loads(line[len(REPORT_MARKER) :])
                except json.JSONDecodeError:
                    payload = {}
                report_data = payload.get("data") or {}
                report_text = payload.get("report") or ""
                report_metrics = payload.get("metrics") or {}
                return None
            text_lines.append(line)
            return None

        async with (
            httpx.AsyncClient(timeout=None) as client,
            client.stream(
                "POST",
                url,
                json=payload,
                headers={"Authorization": f"Bearer {token.token}"},
            ) as response,
        ):
            if response.status_code >= 400:
                body = await response.aread()
                yield AgentEvent(
                    "error",
                    {
                        "message": (
                            f"Hosted agent returned HTTP {response.status_code}: "
                            f"{body.decode('utf-8', 'replace')[:300]}"
                        )
                    },
                )
                return
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[len("data:") :].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                event_type = event.get("type", "")
                if event_type == "response.created":
                    session_id = (event.get("response") or {}).get("agent_session_id", "")
                    if session_id:
                        logger.info(json.dumps({"run_id": run_id, "agent_session_id": session_id}))
                elif event_type == "response.output_text.delta":
                    pending += event.get("delta", "")
                    while "\n" in pending:
                        parsed_line, pending = pending.split("\n", 1)
                        emitted = consume(parsed_line)
                        if emitted:
                            yield emitted
                elif event_type in ("response.failed", "response.incomplete"):
                    response = event.get("response") or {}
                    error = response.get("error") or {}
                    message = error.get("message") or response.get("status") or event_type
                    yield AgentEvent("error", {"message": f"Hosted agent failed: {message}"})
                    return
                elif event_type == "error":
                    error = event.get("error") or {}
                    yield AgentEvent(
                        "error",
                        {"message": f"Hosted agent failed: {error.get('message', 'stream error')}"},
                    )
                    return
                elif event_type == "response.completed":
                    if pending:
                        emitted = consume(pending)
                        pending = ""
                        if emitted:
                            yield emitted
                    report = report_text or "\n".join(text_lines).strip()
                    payload_out: dict = {"report": report}
                    if report_data:
                        payload_out["report_data"] = report_data
                    if report_metrics:
                        payload_out["metrics"] = report_metrics
                    yield AgentEvent("report", payload_out)
        yield AgentEvent("done", {"run_id": run_id})
