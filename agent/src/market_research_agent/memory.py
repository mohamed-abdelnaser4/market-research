import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

from .state import Claim, Source
from .util import now_iso

STALE_AFTER = timedelta(days=30)
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MemoryItem:
    kind: str
    text: str
    retrieved_at: str
    source_url: str = ""
    stale: bool = False
    metadata: dict[str, str] = field(default_factory=dict)


class MemoryStore(Protocol):
    def recall(
        self, query: str, *, limit: int = 5, scope: str | None = None
    ) -> list[MemoryItem]: ...

    def remember_claims(self, claims: list[Claim], *, scope: str | None = None) -> None: ...

    def remember_report(self, *, idea: str, summary: str, scope: str | None = None) -> None: ...

    def remember_useful_sources(
        self, sources: list[Source], *, scope: str | None = None
    ) -> None: ...

    def mark_unhelpful_domain(self, domain: str) -> None: ...

    def is_unhelpful(self, domain: str) -> bool: ...


def _tokens(text: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", text.lower()) if len(token) > 2}


class InMemoryMemoryStore:
    def __init__(self, now: datetime | None = None) -> None:
        self._items: list[MemoryItem] = []
        self._unhelpful: set[str] = set()
        self._now = now

    def _current_time(self) -> datetime:
        return self._now or datetime.now(UTC)

    def recall(self, query: str, *, limit: int = 5, scope: str | None = None) -> list[MemoryItem]:
        query_tokens = _tokens(query)
        scored: list[tuple[int, MemoryItem]] = []
        now = self._current_time()
        for item in self._items:
            overlap = len(query_tokens & _tokens(item.text))
            if overlap == 0:
                continue
            retrieved = datetime.fromisoformat(item.retrieved_at)
            stale = now - retrieved > STALE_AFTER
            scored.append(
                (
                    overlap,
                    MemoryItem(
                        kind=item.kind,
                        text=item.text,
                        retrieved_at=item.retrieved_at,
                        source_url=item.source_url,
                        stale=stale,
                        metadata=item.metadata,
                    ),
                )
            )
        scored.sort(key=lambda pair: (-pair[0], pair[1].retrieved_at), reverse=False)
        return [item for _, item in scored[:limit]]

    def remember_claims(self, claims: list[Claim], *, scope: str | None = None) -> None:
        for claim in claims:
            self._items.append(
                MemoryItem(
                    kind="claim",
                    text=claim["text"],
                    retrieved_at=claim["retrieved_at"],
                    source_url=claim["source_url"],
                    metadata={"subquestion_id": claim["subquestion_id"]},
                )
            )

    def remember_report(self, *, idea: str, summary: str, scope: str | None = None) -> None:
        self._items.append(
            MemoryItem(
                kind="report",
                text=f"{idea}: {summary}",
                retrieved_at=self._current_time().isoformat(),
            )
        )

    def remember_useful_sources(self, sources: list[Source], *, scope: str | None = None) -> None:
        for source in sources:
            self._items.append(
                MemoryItem(
                    kind="source",
                    text=source["title"],
                    retrieved_at=source["retrieved_at"],
                    source_url=source["url"],
                )
            )

    def mark_unhelpful_domain(self, domain: str) -> None:
        self._unhelpful.add(domain)

    def is_unhelpful(self, domain: str) -> bool:
        return domain in self._unhelpful


_DATE_IN_TEXT = re.compile(r"retrieved (\d{4}-\d{2}-\d{2})")


class FoundryMemoryStore:
    def __init__(
        self,
        store_name: str | None = None,
        scope: str | None = None,
        project_endpoint: str | None = None,
    ) -> None:
        self.store_name = store_name or os.environ.get(
            "MEMORY_STORE_NAME", "market-research-memory"
        )
        self.scope = scope or os.environ.get("MEMORY_SCOPE", "market-research")
        self._endpoint = (
            project_endpoint
            or os.environ.get("FOUNDRY_PROJECT_ENDPOINT")
            or os.environ.get("AZURE_AI_PROJECT_ENDPOINT")
        )
        self._credential = None
        self._client = None
        self._store_ready = False
        self._disabled = False
        self._unhelpful: set[str] = set()

    def _get_credential(self):
        if self._credential is None:
            from azure.identity import DefaultAzureCredential

            self._credential = DefaultAzureCredential()
        return self._credential

    def _get_client(self):
        if self._client is None:
            from azure.ai.projects import AIProjectClient

            self._client = AIProjectClient(
                endpoint=self._endpoint, credential=self._get_credential()
            )
        return self._client

    def _ensure_store(self) -> bool:
        if self._disabled:
            return False
        if self._store_ready:
            return True
        if not self._endpoint:
            self._disabled = True
            return False
        try:
            from azure.ai.projects.models import (
                MemoryStoreDefaultDefinition,
                MemoryStoreDefaultOptions,
            )
            from azure.core.exceptions import ResourceNotFoundError

            client = self._get_client()
            try:
                client.beta.memory_stores.get(self.store_name)
            except ResourceNotFoundError:
                client.beta.memory_stores.create(
                    name=self.store_name,
                    description="Cross-run market research memory",
                    definition=MemoryStoreDefaultDefinition(
                        chat_model=os.environ.get(
                            "MEMORY_STORE_CHAT_MODEL_DEPLOYMENT_NAME",
                            os.environ.get("AZURE_AI_MODEL_DEPLOYMENT_NAME", "gpt-5-mini"),
                        ),
                        embedding_model=os.environ.get(
                            "MEMORY_STORE_EMBEDDING_MODEL_DEPLOYMENT_NAME",
                            "text-embedding-3-small",
                        ),
                        options=MemoryStoreDefaultOptions(
                            user_profile_enabled=False, chat_summary_enabled=True
                        ),
                    ),
                )
            self._store_ready = True
            return True
        except Exception as error:  # noqa: BLE001
            logger.warning("Foundry Memory unavailable, continuing without it: %s", error)
            self._disabled = True
            return False

    def _add_items(self, texts: list[str], scope: str | None = None) -> None:
        if not texts or not self._ensure_store():
            return
        effective_scope = scope or self.scope
        try:
            from openai.types.responses import EasyInputMessageParam

            items = []
            for text in texts:
                items.append(
                    EasyInputMessageParam(
                        type="message",
                        role="user",
                        content=f"Please remember this for future market research: {text}",
                    )
                )
                items.append(
                    EasyInputMessageParam(
                        type="message", role="assistant", content=f"Noted: {text}"
                    )
                )
            self._get_client().beta.memory_stores.begin_update_memories(
                name=self.store_name, scope=effective_scope, items=items
            )
        except Exception as error:  # noqa: BLE001
            logger.warning("Failed to write Foundry Memory: %s", error)

    def recall(self, query: str, *, limit: int = 5, scope: str | None = None) -> list[MemoryItem]:
        if not query.strip() or not self._ensure_store():
            return []
        try:
            from langchain_azure_ai.retrievers.azure_ai_memory_retriever import (
                AzureAIMemoryRetriever,
            )

            retriever = AzureAIMemoryRetriever(
                project_endpoint=self._endpoint,
                credential=self._get_credential(),
                store_name=self.store_name,
                scope=scope or self.scope,
                k=limit,
            )
            documents = retriever.invoke(query)
        except Exception as error:  # noqa: BLE001
            logger.warning("Failed to read Foundry Memory: %s", error)
            return []
        items: list[MemoryItem] = []
        now = datetime.now(UTC)
        for document in documents:
            text = document.page_content
            match = _DATE_IN_TEXT.search(text)
            retrieved_at = f"{match.group(1)}T00:00:00+00:00" if match else now_iso()
            retrieved = datetime.fromisoformat(retrieved_at)
            items.append(
                MemoryItem(
                    kind=str(document.metadata.get("kind", "memory")),
                    text=text,
                    retrieved_at=retrieved_at,
                    stale=(now - retrieved) > STALE_AFTER,
                    metadata={
                        "memory_id": str(document.metadata.get("memory_id", "")),
                        "scope": str(document.metadata.get("scope", self.scope)),
                    },
                )
            )
        return items

    def remember_claims(self, claims: list[Claim], *, scope: str | None = None) -> None:
        self._add_items(
            [
                (
                    f"Market research claim (retrieved {claim['retrieved_at'][:10]}, "
                    f"source {claim['source_url']}): {claim['text']}"
                )
                for claim in claims
            ],
            scope,
        )

    def remember_report(self, *, idea: str, summary: str, scope: str | None = None) -> None:
        self._add_items(
            [
                f"Completed market research brief on '{idea}' (retrieved {now_iso()[:10]}): {summary}"
            ],
            scope,
        )

    def remember_useful_sources(self, sources: list[Source], *, scope: str | None = None) -> None:
        self._add_items(
            [
                f"Useful market research source: {source['title']} ({source['url']})"
                for source in sources
            ],
            scope,
        )

    def mark_unhelpful_domain(self, domain: str) -> None:
        self._unhelpful.add(domain)
        self._add_items([f"Domain {domain} was not helpful for market research."])

    def is_unhelpful(self, domain: str) -> bool:
        return domain in self._unhelpful
