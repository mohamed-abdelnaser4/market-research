import json
import re
from datetime import UTC, datetime

STATUS_MARKER = "[[STATUS]]"
REPORT_MARKER = "[[REPORT_DATA]]"
_CLAIM_REF = re.compile(r"\[?\s*(?:cl|mem)-[a-z0-9-]+\s*\]?")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def with_marker(text: str, marker: str, payload: dict) -> str:
    return f"{text}\n{marker}{json.dumps(payload, separators=(',', ':'))}\n"


def strip_claim_refs(text: str) -> str:
    return re.sub(r"\s{2,}", " ", _CLAIM_REF.sub("", text)).strip()


def strip_markers(text: str) -> str:
    lines = [
        line
        for line in text.splitlines()
        if not line.startswith(STATUS_MARKER) and not line.startswith(REPORT_MARKER)
    ]
    return "\n".join(lines).strip()


def node_metrics(
    name: str, started: float, *, tool_calls: int = 0, tokens: int = 0
) -> dict[str, dict[str, float | int]]:
    import time

    return {
        name: {
            "tokens": tokens,
            "tool_calls": tool_calls,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    }
