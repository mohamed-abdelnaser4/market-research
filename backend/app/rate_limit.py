import asyncio
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    reason: str = ""
    retry_after: int = 0


class RateLimiter(Protocol):
    async def check_and_increment(self, key: str) -> RateLimitDecision: ...


class InMemoryRateLimiter:
    def __init__(
        self,
        *,
        per_hour: int,
        per_day: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.per_hour = per_hour
        self.per_day = per_day
        self._clock = clock
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check_and_increment(self, key: str) -> RateLimitDecision:
        async with self._lock:
            now = self._clock()
            events = self._events[key]
            while events and now - events[0] > 86_400:
                events.popleft()
            last_hour = [event for event in events if now - event <= 3_600]
            if len(last_hour) >= self.per_hour:
                retry_after = int(3_600 - (now - last_hour[0])) + 1
                return RateLimitDecision(
                    allowed=False,
                    reason="hourly per-IP limit reached",
                    retry_after=max(retry_after, 1),
                )
            if len(events) >= self.per_day:
                retry_after = int(86_400 - (now - events[0])) + 1
                return RateLimitDecision(
                    allowed=False,
                    reason="daily per-IP limit reached",
                    retry_after=max(retry_after, 1),
                )
            events.append(now)
            return RateLimitDecision(allowed=True)


def _window_ids(key: str, now: datetime) -> tuple[str, str]:
    hour = f"{key}:h:{now.strftime('%Y%m%d%H')}"
    day = f"{key}:d:{now.strftime('%Y%m%d')}"
    return hour, day


def _seconds_until_next_hour(now: datetime) -> int:
    next_hour = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    return max(int((next_hour - now).total_seconds()), 1)


def _seconds_until_next_day(now: datetime) -> int:
    next_day = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(int((next_day - now).total_seconds()), 1)


class CosmosRateLimiter:
    def __init__(
        self,
        *,
        endpoint: str,
        per_hour: int,
        per_day: int,
        database_name: str = "market-research",
        container_name: str = "rate-limits",
        container=None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.per_hour = per_hour
        self.per_day = per_day
        self.database_name = database_name
        self.container_name = container_name
        self._container = container
        self._credential = None
        self._client = None
        self._clock = clock or (lambda: datetime.now(UTC))

    async def _get_container(self):
        if self._container is None:
            from azure.cosmos.aio import CosmosClient
            from azure.identity.aio import DefaultAzureCredential

            self._credential = DefaultAzureCredential()
            self._client = CosmosClient(self.endpoint, self._credential)
            database = self._client.get_database_client(self.database_name)
            self._container = database.get_container_client(self.container_name)
        return self._container

    async def _increment(self, item_id: str, key: str, ttl: int) -> int:
        from azure.cosmos.exceptions import (
            CosmosResourceExistsError,
            CosmosResourceNotFoundError,
        )

        container = await self._get_container()
        operations = [{"op": "incr", "path": "/count", "value": 1}]
        try:
            updated = await container.patch_item(
                item=item_id, partition_key=key, patch_operations=operations
            )
            return int(updated["count"])
        except CosmosResourceNotFoundError:
            try:
                await container.create_item({"id": item_id, "key": key, "count": 1, "ttl": ttl})
                return 1
            except CosmosResourceExistsError:
                updated = await container.patch_item(
                    item=item_id, partition_key=key, patch_operations=operations
                )
                return int(updated["count"])

    async def check_and_increment(self, key: str) -> RateLimitDecision:
        now = self._clock()
        hour_id, day_id = _window_ids(key, now)
        hour_count = await self._increment(hour_id, key, ttl=7_200)
        if hour_count > self.per_hour:
            return RateLimitDecision(
                allowed=False,
                reason="hourly per-IP limit reached",
                retry_after=_seconds_until_next_hour(now),
            )
        day_count = await self._increment(day_id, key, ttl=172_800)
        if day_count > self.per_day:
            return RateLimitDecision(
                allowed=False,
                reason="daily per-IP limit reached",
                retry_after=_seconds_until_next_day(now),
            )
        return RateLimitDecision(allowed=True)
