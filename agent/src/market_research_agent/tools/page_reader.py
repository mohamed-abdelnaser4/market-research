import time
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"


@dataclass(frozen=True)
class ExtractResult:
    url: str
    text: str
    ok: bool
    error: str = ""


class TavilyQuotaExhausted(RuntimeError):
    pass


class TavilyAuthError(RuntimeError):
    pass


class PageReader(Protocol):
    def extract(
        self, urls: list[str], *, depth: Literal["basic", "advanced"] = "basic"
    ) -> list[ExtractResult]: ...


_STUB_TEXT = {
    "default": (
        "The category generated 4.2 billion USD in revenue in 2025, growing 18 percent. "
        "Three competitors hold 41 percent combined market share. "
        "Customers pay between 20 and 200 USD per seat each month. "
        "The regulator requires a data processing agreement before launch. "
        "Content marketing reduced acquisition cost by 12 percent."
    ),
    "regulator": (
        "Registration is required before processing customer data. "
        "Fines reach 4 percent of annual revenue for violations. "
        "A data processing agreement is mandatory for every vendor."
    ),
    "pricing": (
        "62 percent of surveyed teams already pay for a substitute tool. "
        "Median willingness to pay is 45 USD per seat. "
        "Annual discounts average 15 percent."
    ),
}


class StubPageReader:
    def extract(
        self, urls: list[str], *, depth: Literal["basic", "advanced"] = "basic"
    ) -> list[ExtractResult]:
        results = []
        for url in urls:
            if "regulator" in url:
                text = _STUB_TEXT["regulator"]
            elif "pricing" in url:
                text = _STUB_TEXT["pricing"]
            else:
                text = _STUB_TEXT["default"]
            if depth == "advanced":
                text += " Table 1: segment revenue 1.1 billion USD, growth 22 percent."
            results.append(ExtractResult(url=url, text=text, ok=True))
        return results


class TavilyPageReader:
    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.Client | None = None,
        max_retries: int = 2,
        timeout: float = 60.0,
    ) -> None:
        self.api_key = api_key
        self._client = client or httpx.Client(timeout=timeout)
        self.max_retries = max_retries

    def extract(
        self, urls: list[str], *, depth: Literal["basic", "advanced"] = "basic"
    ) -> list[ExtractResult]:
        if not urls:
            return []
        results: list[ExtractResult] = []
        for start in range(0, len(urls), 20):
            results.extend(self._extract_batch(urls[start : start + 20], depth))
        return results

    def _extract_batch(
        self, urls: list[str], depth: Literal["basic", "advanced"]
    ) -> list[ExtractResult]:
        payload = {
            "api_key": self.api_key,
            "urls": urls,
            "extract_depth": depth,
            "format": "markdown",
        }
        attempt = 0
        while True:
            response = self._client.post(TAVILY_EXTRACT_URL, json=payload)
            if response.status_code == 429 and attempt < self.max_retries:
                retry_after = float(response.headers.get("Retry-After", "5"))
                time.sleep(min(retry_after, 30))
                attempt += 1
                continue
            break
        if response.status_code in (432, 433):
            raise TavilyQuotaExhausted("Tavily quota exhausted")
        if response.status_code == 401:
            raise TavilyAuthError("Tavily authentication failed")
        response.raise_for_status()
        body = response.json()
        extracted: list[ExtractResult] = []
        for item in body.get("results", []):
            extracted.append(
                ExtractResult(url=item.get("url", ""), text=item.get("raw_content", ""), ok=True)
            )
        for item in body.get("failed_results", []):
            extracted.append(
                ExtractResult(
                    url=item.get("url", ""),
                    text="",
                    ok=False,
                    error=item.get("error", "extraction failed"),
                )
            )
        seen = {result.url for result in extracted}
        for url in urls:
            if url not in seen:
                extracted.append(
                    ExtractResult(url=url, text="", ok=False, error="missing from response")
                )
        return extracted
