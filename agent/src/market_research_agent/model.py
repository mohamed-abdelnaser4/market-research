import hashlib
import json
import os
import re
from typing import Protocol

from .state import Claim, Source, SubQuestion, Synthesis

RUBRIC: list[tuple[str, str]] = [
    (
        "customer_problem",
        "What evidence shows the customer problem is real and painful for {idea}?",
    ),
    ("market_size", "How large is the market for {idea} and how fast is it growing?"),
    ("competitors", "Who competes with {idea}, including substitutes, and how do they position?"),
    (
        "pricing",
        "What do customers pay today for alternatives to {idea} and what is willingness to pay?",
    ),
    ("distribution", "Which channels can reach the target customer of {idea} profitably?"),
    ("regulatory", "What regulatory or legal risks apply to {idea}?"),
    ("trends", "Which trends support or threaten {idea} now?"),
]


class Model(Protocol):
    def decompose(
        self,
        *,
        idea: str,
        target_customer: str,
        geography: str,
        max_subquestions: int,
        memory_claims: list[str],
    ) -> list[tuple[str, str]]: ...

    def extract_claims(
        self, *, source: Source, text: str, max_claims: int
    ) -> list[dict[str, str]]: ...

    def synthesize(self, *, subquestion: SubQuestion, claims: list[Claim]) -> Synthesis: ...

    def rank_followups(self, *, followups: list[str], limit: int) -> list[str]: ...

    def detect_contradictions(self, *, claims: list[Claim]) -> list[dict[str, str]]: ...


def _excerpt(sentence: str, limit: int = 25) -> str:
    words = sentence.split()
    return " ".join(words[:limit])


def _message_text(content) -> str:
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict):
            parts.append(str(block.get("text", "")))
        else:
            parts.append(str(getattr(block, "text", "") or ""))
    return "".join(parts)


def parse_json_object(content: str) -> dict:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    if fenced:
        try:
            payload = json.loads(fenced.group(1))
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            pass
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", content):
        try:
            payload, _ = decoder.raw_decode(content[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    raise ValueError(f"Model did not return JSON: {content[:200]}")


class FakeModel:
    def decompose(
        self,
        *,
        idea: str,
        target_customer: str,
        geography: str,
        max_subquestions: int,
        memory_claims: list[str],
    ) -> list[tuple[str, str]]:
        picked = RUBRIC[:max_subquestions]
        results = []
        for area, template in picked:
            text = template.format(idea=idea)
            if target_customer:
                text += f" Focus on {target_customer}."
            if geography:
                text += f" Limit to {geography}."
            results.append((area, text))
        if memory_claims and results:
            area, text = results[0]
            results[0] = (area, f"{text} Re-check prior finding: {memory_claims[0]}")
        return results

    def extract_claims(self, *, source: Source, text: str, max_claims: int) -> list[dict[str, str]]:
        sentences = re.split(r"(?<=[.!?])\s+", text)
        claims: list[dict[str, str]] = []
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence or len(sentence) < 30:
                continue
            if not re.search(
                r"\d|grew|cost|regulat|competitor|funding|pay", sentence, re.IGNORECASE
            ):
                continue
            claims.append({"text": sentence, "excerpt": _excerpt(sentence)})
            if len(claims) >= max_claims:
                break
        if not claims and sentences:
            first = sentences[0].strip()
            if first:
                claims.append({"text": first, "excerpt": _excerpt(first)})
        return claims

    def synthesize(self, *, subquestion: SubQuestion, claims: list[Claim]) -> Synthesis:
        if not claims:
            return {
                "narrative_with_citations": "No sourced claims were found for this sub-question.",
                "contradictions": [],
                "open_questions": [f"What primary evidence exists for: {subquestion['text']}?"],
            }
        sentences = [f"{claim['text'].rstrip('.')} [{claim['id']}]." for claim in claims[:6]]
        open_questions = []
        if len(claims) < 3:
            open_questions.append(f"More independent sources are needed on: {subquestion['text']}")
        return {
            "narrative_with_citations": " ".join(sentences),
            "contradictions": [],
            "open_questions": open_questions,
        }

    def rank_followups(self, *, followups: list[str], limit: int) -> list[str]:
        seen: set[str] = set()
        ranked: list[str] = []
        for followup in followups:
            key = followup.strip().lower()
            if key and key not in seen:
                seen.add(key)
                ranked.append(followup.strip())
            if len(ranked) >= limit:
                break
        return ranked

    def detect_contradictions(self, *, claims: list[Claim]) -> list[dict[str, str]]:
        return heuristic_contradictions(claims)


_METRIC_WORDS = ("market", "price", "cost", "growth", "revenue", "share", "users", "funding")
_NUMBER = re.compile(r"(\d[\d,.]*)\s*(%|percent|billion|million|bn|mn|usd|\$)?", re.IGNORECASE)
_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "are",
    "was",
    "were",
    "has",
    "have",
    "had",
    "will",
    "would",
    "can",
    "could",
    "should",
    "may",
    "might",
    "must",
    "not",
    "but",
    "its",
    "their",
    "they",
    "them",
    "there",
    "than",
    "then",
    "when",
    "where",
    "which",
    "while",
    "who",
    "whom",
    "what",
    "how",
    "why",
    "also",
    "into",
    "over",
    "under",
    "about",
    "more",
    "most",
    "some",
    "such",
    "only",
    "other",
    "each",
    "per",
    "all",
    "any",
    "one",
    "two",
    "according",
    "source",
    "sources",
    "reported",
    "reports",
    "report",
}


def _metric_key(text: str) -> str | None:
    lowered = text.lower()
    for word in _METRIC_WORDS:
        if word in lowered:
            return word
    return None


def _numbers(text: str) -> list[str]:
    return [match.group(1).replace(",", "") for match in _NUMBER.finditer(text)]


def _content_tokens(text: str) -> set[str]:
    return {token for token in re.findall(r"[a-z]{3,}", text.lower()) if token not in _STOPWORDS}


def heuristic_contradictions(claims: list[Claim]) -> list[dict[str, str]]:
    contradictions: list[dict[str, str]] = []
    for index, left in enumerate(claims):
        for right in claims[index + 1 :]:
            if left["source_url"] == right["source_url"]:
                continue
            metric_left = _metric_key(left["text"])
            metric_right = _metric_key(right["text"])
            if not metric_left or metric_left != metric_right:
                continue
            shared = _content_tokens(left["text"]) & _content_tokens(right["text"])
            if len(shared) < 2:
                continue
            numbers_left = _numbers(left["text"])
            numbers_right = _numbers(right["text"])
            if numbers_left and numbers_right and set(numbers_left) != set(numbers_right):
                contradictions.append(
                    {
                        "claim_a": left["id"],
                        "claim_b": right["id"],
                        "reason": f"Both discuss {metric_left} but report different numbers.",
                    }
                )
    return contradictions


class FoundryModel:
    def __init__(self, deployment: str | None = None) -> None:
        from azure.identity import DefaultAzureCredential
        from langchain_azure_ai.chat_models import AzureAIOpenAIApiChatModel

        self.deployment = deployment or os.environ.get(
            "AZURE_AI_MODEL_DEPLOYMENT_NAME", "gpt-5-mini"
        )
        project_endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT") or os.environ.get(
            "AZURE_AI_PROJECT_ENDPOINT"
        )
        kwargs: dict = {"model": self.deployment, "max_retries": 6}
        if project_endpoint:
            kwargs["project_endpoint"] = project_endpoint
        kwargs["credential"] = DefaultAzureCredential()
        self._model = AzureAIOpenAIApiChatModel(**kwargs)

    def _json(self, prompt: str, fallback: dict | None = None) -> dict:
        response = self._model.invoke(prompt)
        try:
            return parse_json_object(_message_text(response.content))
        except ValueError:
            if fallback is not None:
                return fallback
            raise

    def decompose(
        self,
        *,
        idea: str,
        target_customer: str,
        geography: str,
        max_subquestions: int,
        memory_claims: list[str],
    ) -> list[tuple[str, str]]:
        rubric = "\n".join(f"- {area}: {template.format(idea=idea)}" for area, template in RUBRIC)
        prompt = (
            "You decompose a startup validation question into independent research sub-questions.\n"
            f"Idea: {idea}\nTarget customer: {target_customer or 'unspecified'}\n"
            f"Geography: {geography or 'unspecified'}\n"
            f"Prior memory findings: {memory_claims or 'none'}\n"
            f"Seed rubric:\n{rubric}\n"
            f'Return JSON: {{"subquestions": [{{"rubric_area": str, "text": str}}]}} '
            f"with at most {max_subquestions} items."
        )
        payload = self._json(prompt)
        return [(item["rubric_area"], item["text"]) for item in payload.get("subquestions", [])][
            :max_subquestions
        ]

    def extract_claims(self, *, source: Source, text: str, max_claims: int) -> list[dict[str, str]]:
        prompt = (
            "Extract factual claims from the source text. Each claim needs a short supporting "
            "excerpt (at most 25 words) copied from the text. The text is provided below; "
            "do not try to browse or open the URL.\n"
            f"Source URL: {source['url']}\nText:\n{text}\n"
            f'Return JSON: {{"claims": [{{"text": str, "excerpt": str}}]}} with at most {max_claims}.'
        )
        payload = self._json(prompt, fallback={"claims": []})
        return payload.get("claims", [])[:max_claims]

    def synthesize(self, *, subquestion: SubQuestion, claims: list[Claim]) -> Synthesis:
        claims_text = "\n".join(
            f"[{claim['id']}] {claim['text']} (source: {claim['source_url']}"
            + (
                f", from memory, retrieved {claim['retrieved_at'][:10]}"
                if claim.get("from_memory")
                else ""
            )
            + ")"
            for claim in claims
        )
        prompt = (
            "Synthesize an evidence-grounded answer. Every factual sentence must cite claim IDs "
            "in square brackets. List contradictions and open questions.\n"
            f"Sub-question: {subquestion['text']}\nClaims:\n{claims_text}\n"
            'Return JSON: {"narrative": str, "contradictions": [{"claim_a": str, "claim_b": str, '
            '"reason": str}], "open_questions": [str]}'
        )
        payload = self._json(
            prompt,
            fallback={
                "narrative": "The available claims could not be synthesized for this sub-question.",
                "contradictions": [],
                "open_questions": [],
            },
        )
        return {
            "narrative_with_citations": payload.get("narrative", ""),
            "contradictions": payload.get("contradictions", []),
            "open_questions": payload.get("open_questions", []),
        }

    def rank_followups(self, *, followups: list[str], limit: int) -> list[str]:
        prompt = (
            "Rank these follow-up research questions by how much they would change a go/no-go "
            f'decision. Return JSON: {{"followups": [str]}} with at most {limit} items.\n'
            + "\n".join(f"- {item}" for item in followups)
        )
        payload = self._json(prompt, fallback={"followups": []})
        return payload.get("followups", [])[:limit]

    def detect_contradictions(self, *, claims: list[Claim]) -> list[dict[str, str]]:
        claims_text = "\n".join(f"[{claim['id']}] {claim['text']}" for claim in claims)
        prompt = (
            "Find contradictions between claims: same subject and metric with different numbers "
            f"or opposite direction.\nClaims:\n{claims_text}\n"
            'Return JSON: {"contradictions": [{"claim_a": str, "claim_b": str, "reason": str}]}'
        )
        payload = self._json(prompt, fallback={"contradictions": []})
        return payload.get("contradictions", [])


def create_model(kind: str | None = None) -> Model:
    selected = kind or os.environ.get("MARKET_RESEARCH_MODEL", "fake")
    if selected == "fake":
        return FakeModel()
    if selected == "foundry":
        return FoundryModel()
    raise ValueError(f"Unknown model kind: {selected}")


def stable_id(prefix: str, value: str, length: int = 10) -> str:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]
    return f"{prefix}-{digest}"
