import asyncio
import json
import logging
import os
import time
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from market_research_agent import CEILINGS, DEFAULTS, clamp_config
from market_research_agent.tools.page_reader import TavilyAuthError, TavilyQuotaExhausted
from pydantic import BaseModel

from .agent_client import (
    AgentClient,
    AgentRequest,
    FoundryAgentClient,
    LocalAgentClient,
)
from .gate import RunGate
from .rate_limit import CosmosRateLimiter, InMemoryRateLimiter, RateLimiter
from .runs import RunRecord, RunRegistry
from .security import client_ip, daily_salt, hash_ip
from .settings import Settings, load_settings

logger = logging.getLogger("market_research")


class ResearchRequest(BaseModel):
    idea: str
    target_customer: str = ""
    geography: str = ""
    rounds: int | None = None
    subquestions: int | None = None
    sources_per_subquestion: int | None = None


def _configure_telemetry() -> None:
    connection_string = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not connection_string:
        return
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
    except ImportError:
        return
    configure_azure_monitor(connection_string=connection_string)


def _configure_logging(settings: Settings) -> None:
    logger.setLevel(settings.log_level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)


def _default_agent_client(settings: Settings) -> AgentClient:
    if settings.agent_mode == "foundry":
        return FoundryAgentClient(
            project_endpoint=settings.foundry_project_endpoint,
            agent_name=settings.foundry_agent_name,
        )
    return LocalAgentClient()


def create_app(
    settings: Settings | None = None,
    agent_client: AgentClient | None = None,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    resolved = settings or load_settings()
    _configure_telemetry()
    _configure_logging(resolved)
    agent = agent_client or _default_agent_client(resolved)
    if rate_limiter is None:
        if resolved.rate_limit_backend == "cosmos" and resolved.cosmos_endpoint:
            rate_limiter = CosmosRateLimiter(
                endpoint=resolved.cosmos_endpoint,
                per_hour=resolved.per_ip_per_hour,
                per_day=resolved.per_ip_per_day,
                database_name=resolved.cosmos_database,
                container_name=resolved.cosmos_container,
            )
        else:
            rate_limiter = InMemoryRateLimiter(
                per_hour=resolved.per_ip_per_hour, per_day=resolved.per_ip_per_day
            )
    limiter = rate_limiter
    gate = RunGate(resolved.max_concurrent_runs)
    registry = RunRegistry()

    app = FastAPI(title="Market Research API")

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/api/config")
    async def config() -> dict:
        return {
            "defaults": asdict(DEFAULTS),
            "ceilings": asdict(CEILINGS),
            "available": not resolved.kill_switch,
            "max_idea_chars": resolved.max_idea_chars,
            "limits": {
                "per_ip_per_hour": resolved.per_ip_per_hour,
                "per_ip_per_day": resolved.per_ip_per_day,
                "max_concurrent_runs": resolved.max_concurrent_runs,
                "run_timeout_seconds": resolved.run_timeout_seconds,
            },
        }

    @app.post("/api/research")
    async def research(payload: ResearchRequest, request: Request) -> dict:
        idea = payload.idea.strip()
        if not idea:
            raise HTTPException(status_code=422, detail="Idea text is required.")
        if len(idea) > resolved.max_idea_chars:
            raise HTTPException(
                status_code=422,
                detail=f"Idea text is capped at {resolved.max_idea_chars} characters.",
            )
        if resolved.kill_switch:
            raise HTTPException(status_code=503, detail="Runs are temporarily disabled.")

        if not await gate.try_acquire():
            raise HTTPException(
                status_code=429,
                detail="Too many concurrent runs. Try again shortly.",
            )

        ip = client_ip(request, trust_forwarded_headers=resolved.trust_forwarded_headers)
        ip_hash = hash_ip(ip, daily_salt(resolved.ip_hash_salt))
        decision = await limiter.check_and_increment(ip_hash)
        if not decision.allowed:
            await gate.release()
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit reached: {decision.reason}.",
                headers={"Retry-After": str(decision.retry_after)},
            )

        run_config = clamp_config(
            max_rounds=payload.rounds,
            max_subquestions=payload.subquestions,
            max_sources_per_subquestion=payload.sources_per_subquestion,
        )
        agent_request = AgentRequest(
            idea=idea,
            target_customer=payload.target_customer.strip(),
            geography=payload.geography.strip(),
            memory_scope=f"user-{ip_hash}",
            config=run_config,
        )
        record = registry.create()

        async def execute(record: RunRecord) -> None:
            started = time.perf_counter()
            outcome = "completed"
            try:
                async with asyncio.timeout(resolved.run_timeout_seconds):
                    async for event in agent.stream(agent_request, record.run_id):
                        if event.event == "error":
                            outcome = "agent_error"
                        record.apply(event)
            except asyncio.CancelledError:
                outcome = "cancelled"
                record.status = "cancelled"
                record.error = "The run was cancelled."
                record.finished_at = time.time()
                record.touch()
                raise
            except TimeoutError:
                outcome = "timeout"
                record.status = "failed"
                record.error = "The run timed out."
                record.finished_at = time.time()
                record.touch()
            except TavilyQuotaExhausted:
                outcome = "quota_exhausted"
                record.status = "failed"
                record.error = "Page-reading quota is exhausted. The run was aborted."
                record.finished_at = time.time()
                record.touch()
            except TavilyAuthError:
                outcome = "auth_error"
                record.status = "failed"
                record.error = "Page-reading authentication failed. The run was aborted."
                record.finished_at = time.time()
                record.touch()
            except Exception:
                outcome = "error"
                logger.exception("run %s failed", record.run_id)
                record.status = "failed"
                record.error = "The run failed. Check the server logs."
                record.finished_at = time.time()
                record.touch()
            finally:
                await gate.release()
                logger.info(
                    json.dumps(
                        {
                            "run_id": record.run_id,
                            "ip_hash": ip_hash,
                            "config": asdict(run_config),
                            "outcome": outcome,
                            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                            "metrics": record.metrics,
                        }
                    )
                )

        record.task = asyncio.create_task(execute(record))
        return {"run_id": record.run_id, "status": record.status}

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str, since: int | None = None) -> dict:
        record = registry.get(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        if since is not None and since == record.version:
            return {
                "run_id": run_id,
                "status": record.status,
                "version": record.version,
                "unchanged": True,
            }
        return record.snapshot()

    @app.delete("/api/runs/{run_id}")
    async def cancel_run(run_id: str) -> dict:
        record = registry.get(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        if record.task is not None and not record.task.done():
            record.task.cancel()
        return {"run_id": run_id, "status": "cancelling"}

    if resolved.static_dir:
        static_path = Path(resolved.static_dir)
        if static_path.is_dir():
            app.mount("/", StaticFiles(directory=static_path, html=True), name="ui")

    return app


app = create_app()
