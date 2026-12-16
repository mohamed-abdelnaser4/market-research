import asyncio
import time
import uuid
from dataclasses import dataclass, field

from .agent_client import AgentEvent

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


@dataclass
class RunRecord:
    run_id: str
    status: str = "running"
    version: int = 0
    round: int = 1
    subquestions: dict[str, dict] = field(default_factory=dict)
    report: str = ""
    report_data: dict = field(default_factory=dict)
    error: str = ""
    metrics: dict = field(default_factory=dict)
    finished_at: float | None = None
    task: asyncio.Task | None = None

    def touch(self) -> None:
        self.version += 1

    def apply(self, event: AgentEvent) -> None:
        if event.event == "status":
            data = event.data
            if data.get("round"):
                self.round = int(data["round"])
            changed = False
            for item in data.get("subquestions") or []:
                existing = self.subquestions.get(item["id"], {})
                self.subquestions[item["id"]] = {
                    "id": item["id"],
                    "text": item.get("text") or existing.get("text", ""),
                    "status": item["status"],
                }
                changed = True
            if changed:
                self.touch()
        elif event.event == "report":
            self.status = "completed"
            self.report = event.data.get("report", "")
            self.report_data = event.data.get("report_data") or {}
            self.metrics = event.data.get("metrics") or {}
            self.finished_at = time.time()
            self.touch()
        elif event.event == "error":
            self.status = "failed"
            self.error = event.data.get("message", "The run failed.")
            self.finished_at = time.time()
            self.touch()
        elif event.event == "done":
            if self.status == "running":
                self.status = "completed"
            self.finished_at = self.finished_at or time.time()
            self.touch()

    def snapshot(self) -> dict:
        return {
            "run_id": self.run_id,
            "status": self.status,
            "version": self.version,
            "round": self.round,
            "subquestions": list(self.subquestions.values()),
            "report": self.report,
            "report_data": self.report_data,
            "error": self.error,
        }


class RunRegistry:
    def __init__(self, retention_seconds: int = 900) -> None:
        self._runs: dict[str, RunRecord] = {}
        self._retention = retention_seconds

    def create(self) -> RunRecord:
        self._prune()
        record = RunRecord(run_id=uuid.uuid4().hex)
        self._runs[record.run_id] = record
        return record

    def get(self, run_id: str) -> RunRecord | None:
        self._prune()
        return self._runs.get(run_id)

    def _prune(self) -> None:
        cutoff = time.time() - self._retention
        expired = [
            run_id
            for run_id, record in self._runs.items()
            if record.finished_at is not None and record.finished_at < cutoff
        ]
        for run_id in expired:
            del self._runs[run_id]
