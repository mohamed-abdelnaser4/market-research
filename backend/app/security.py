import hashlib
from datetime import UTC, date, datetime

from fastapi import Request


def client_ip(request: Request, *, trust_forwarded_headers: bool) -> str:
    if trust_forwarded_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    if request.client is None:
        return "unknown"
    return request.client.host


def daily_salt(configured_salt: str, *, today: date | None = None) -> str:
    day = (today or datetime.now(UTC).date()).isoformat()
    base = configured_salt or "market-research-local"
    return f"{base}:{day}"


def hash_ip(ip: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{ip}".encode()).hexdigest()[:32]
