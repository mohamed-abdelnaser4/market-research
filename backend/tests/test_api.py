import asyncio
import json
import time

from fastapi.testclient import TestClient
from market_research_agent import CEILINGS

from app.agent_client import AgentEvent
from app.gate import RunGate
from app.main import create_app
from app.rate_limit import InMemoryRateLimiter
from app.settings import Settings


class FakeAgentClient:
    def __init__(self) -> None:
        self.requests = []

    async def stream(self, request, run_id):
        self.requests.append(request)
        yield AgentEvent(
            "status",
            {
                "node": "decompose",
                "round": 1,
                "subquestions": [{"id": "sq-1", "text": "Question one?", "status": "new"}],
            },
        )
        yield AgentEvent(
            "status",
            {
                "node": "foreman",
                "subquestions": [{"id": "sq-1", "text": "Question one?", "status": "synthesized"}],
            },
        )
        yield AgentEvent(
            "report",
            {
                "report": "# Report",
                "report_data": {"idea": request.idea, "sections": [], "sources": []},
                "metrics": {"foreman": {"tool_calls": 1, "duration_ms": 2.0}},
            },
        )
        yield AgentEvent("done", {"run_id": run_id})


class SlowAgentClient(FakeAgentClient):
    async def stream(self, request, run_id):
        self.requests.append(request)
        await asyncio.sleep(30)
        yield AgentEvent("done", {"run_id": run_id})


def make_app(**overrides):
    defaults = {
        "per_ip_per_hour": 2,
        "per_ip_per_day": 5,
        "run_timeout_seconds": 30,
        "max_concurrent_runs": 2,
    }
    defaults.update(overrides)
    settings = Settings(**defaults)
    fake = FakeAgentClient()
    app = create_app(settings=settings, agent_client=fake)
    return TestClient(app), fake


def wait_for_run(client: TestClient, run_id: str, timeout: float = 5.0) -> dict:
    deadline = time.monotonic() + timeout
    body: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        body = response.json()
        if body["status"] in ("completed", "failed", "cancelled"):
            return body
        time.sleep(0.02)
    return body


def test_healthz():
    client, _ = make_app()
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_config_endpoint_reports_defaults_and_ceilings():
    client, _ = make_app()
    body = client.get("/api/config").json()
    assert body["defaults"] == {
        "max_rounds": 2,
        "max_subquestions": 4,
        "max_sources_per_subquestion": 3,
    }
    assert body["ceilings"] == {
        "max_rounds": 3,
        "max_subquestions": 6,
        "max_sources_per_subquestion": 5,
    }
    assert body["available"] is True


def test_research_run_completes_and_exposes_snapshot():
    client, _ = make_app()
    with client:
        response = client.post("/api/research", json={"idea": "AI tutor for nurses"})
        assert response.status_code == 200
        run_id = response.json()["run_id"]
        body = wait_for_run(client, run_id)
        assert body["status"] == "completed"
        assert body["report_data"]["idea"] == "AI tutor for nurses"
        assert body["subquestions"][0]["status"] == "synthesized"
        assert body["version"] > 0

        unchanged = client.get(f"/api/runs/{run_id}?since={body['version']}").json()
        assert unchanged["unchanged"] is True

        missing = client.get("/api/runs/does-not-exist")
        assert missing.status_code == 404


def test_cancel_run_stops_the_task():
    settings = Settings(per_ip_per_hour=10, per_ip_per_day=10, run_timeout_seconds=60)
    fake = SlowAgentClient()
    app = create_app(settings=settings, agent_client=fake)
    with TestClient(app) as client:
        run_id = client.post("/api/research", json={"idea": "Slow one"}).json()["run_id"]
        cancelled = client.delete(f"/api/runs/{run_id}")
        assert cancelled.status_code == 200
        deadline = time.monotonic() + 5
        body: dict = {}
        while time.monotonic() < deadline:
            body = client.get(f"/api/runs/{run_id}").json()
            if body["status"] == "cancelled":
                break
            time.sleep(0.02)
        assert body["status"] == "cancelled"


def test_requested_limits_are_clamped_to_ceilings():
    client, fake = make_app()
    with client:
        run_id = client.post(
            "/api/research",
            json={
                "idea": "Clamp test",
                "rounds": 99,
                "subquestions": 99,
                "sources_per_subquestion": 99,
            },
        ).json()["run_id"]
        wait_for_run(client, run_id)
    assert fake.requests[0].config == CEILINGS


def test_oversized_idea_is_rejected():
    client, _ = make_app()
    response = client.post("/api/research", json={"idea": "x" * 1501})
    assert response.status_code == 422


def test_empty_idea_is_rejected():
    client, _ = make_app()
    response = client.post("/api/research", json={"idea": "   "})
    assert response.status_code == 422


def test_kill_switch_disables_runs():
    client, _ = make_app(kill_switch=True)
    response = client.post("/api/research", json={"idea": "Blocked"})
    assert response.status_code == 503
    assert client.get("/api/config").json()["available"] is False


def test_per_ip_rate_limit():
    client, _ = make_app()
    with client:
        first = client.post("/api/research", json={"idea": "One"})
        second = client.post("/api/research", json={"idea": "Two"})
        third = client.post("/api/research", json={"idea": "Three"})
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert "Rate limit" in third.json()["detail"]
    assert "Retry-After" in third.headers


def test_run_gate_limits_concurrency():
    async def scenario():
        gate = RunGate(1)
        assert await gate.try_acquire() is True
        assert await gate.try_acquire() is False
        await gate.release()
        assert await gate.try_acquire() is True

    asyncio.run(scenario())


def test_rate_limiter_windows_with_fake_clock():
    now = {"value": 1000.0}

    async def scenario():
        limiter = InMemoryRateLimiter(per_hour=2, per_day=5, clock=lambda: now["value"])
        assert (await limiter.check_and_increment("ip")).allowed
        assert (await limiter.check_and_increment("ip")).allowed
        blocked = await limiter.check_and_increment("ip")
        assert blocked.allowed is False
        assert blocked.retry_after > 0
        now["value"] += 3_601
        assert (await limiter.check_and_increment("ip")).allowed

    asyncio.run(scenario())


def test_unknown_fields_are_ignored():
    client, _ = make_app()
    response = client.post(
        "/api/research", json={"idea": "Valid", "surprise": json.dumps({"a": 1})}
    )
    assert response.status_code == 200


class FakeCosmosContainer:
    def __init__(self):
        self.items = {}

    async def patch_item(self, item, partition_key, patch_operations):
        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        if item not in self.items:
            raise CosmosResourceNotFoundError(message="not found")
        for operation in patch_operations:
            if operation["op"] == "incr":
                self.items[item]["count"] += operation["value"]
        return dict(self.items[item])

    async def create_item(self, body):
        from azure.cosmos.exceptions import CosmosResourceExistsError

        if body["id"] in self.items:
            raise CosmosResourceExistsError(message="exists")
        self.items[body["id"]] = dict(body)
        return dict(body)


def test_cosmos_rate_limiter_windows():
    from datetime import UTC, datetime

    from app.rate_limit import CosmosRateLimiter

    now = {"value": datetime(2026, 12, 12, 10, 15, tzinfo=UTC)}
    container = FakeCosmosContainer()
    limiter = CosmosRateLimiter(
        endpoint="https://example.documents.azure.com",
        per_hour=2,
        per_day=5,
        container=container,
        clock=lambda: now["value"],
    )

    async def scenario():
        assert (await limiter.check_and_increment("ip")).allowed
        assert (await limiter.check_and_increment("ip")).allowed
        blocked = await limiter.check_and_increment("ip")
        assert blocked.allowed is False
        assert blocked.reason == "hourly per-IP limit reached"
        assert blocked.retry_after > 0
        now["value"] = now["value"].replace(hour=11)
        assert (await limiter.check_and_increment("ip")).allowed

    asyncio.run(scenario())
    assert all(item.get("ttl", 0) > 0 for item in container.items.values())


def test_client_ip_uses_rightmost_forwarded_address():
    from starlette.requests import Request

    from app.security import client_ip

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-forwarded-for", b"1.2.3.4, 5.6.7.8")],
        "client": ("10.0.0.1", 1234),
    }
    request = Request(scope)
    assert client_ip(request, trust_forwarded_headers=True) == "5.6.7.8"
    assert client_ip(request, trust_forwarded_headers=False) == "10.0.0.1"
