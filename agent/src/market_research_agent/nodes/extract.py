import hashlib
import time
from urllib.parse import urlparse

from ..config import MAX_PDF_CHARS, MAX_WEB_CHARS
from ..model import Model
from ..state import Claim, ExtractInput
from ..tools.page_reader import PageReader
from ..util import node_metrics


def _is_pdf(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".pdf")


def make_extract(model: Model, page_reader: PageReader):
    def extract(state: ExtractInput) -> dict:
        started = time.perf_counter()
        source = state["source"]
        results = page_reader.extract([source["url"]], depth="basic")
        result = results[0] if results else None
        if result is None or not result.ok or not result.text.strip():
            results = page_reader.extract([source["url"]], depth="advanced")
            result = results[0] if results else None
        if result is None or not result.ok or not result.text.strip():
            note = result.error if result else "no result"
            return {
                "sources": [{**source, "extracted": True, "note": f"skipped: {note}"}],
                "metrics": node_metrics("extract", started, tool_calls=2),
            }
        limit = MAX_PDF_CHARS if _is_pdf(source["url"]) else MAX_WEB_CHARS
        text = result.text[:limit]
        extracted = model.extract_claims(source=source, text=text, max_claims=5)
        claims: list[Claim] = [
            {
                "id": f"cl-{source['id'][4:]}-{index + 1}",
                "subquestion_id": source["subquestion_id"],
                "text": item["text"],
                "source_url": source["url"],
                "excerpt": item["excerpt"],
                "retrieved_at": source["retrieved_at"],
                "from_memory": False,
            }
            for index, item in enumerate(extracted)
        ]
        return {
            "sources": [
                {
                    **source,
                    "extracted": True,
                    "text_hash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                }
            ],
            "claims": claims,
            "metrics": node_metrics("extract", started, tool_calls=1),
        }

    return extract
