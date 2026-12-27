"""Language-model providers: OpenAI-compatible (Groq / OpenAI) and a deterministic offline one."""

import json
from typing import Literal, Protocol

from openai import AsyncOpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

from app.agent import prompts
from app.guardrails.scope import (
    asks_own_leave_balance,
    check_scope,
    is_explicit_ticket_request,
    mentions_leave_balance,
)
from app.guardrails.validation import extract_employee_ids
from app.rag.retrieval import RetrievedChunk
from app.rag.text import terms

Intent = Literal["policy_question", "leave_balance", "create_ticket", "out_of_scope", "unsafe"]
Category = Literal["hardware", "software", "network", "access", "security", "other"]
Priority = Literal["low", "medium", "high", "critical"]


class Classification(BaseModel):
    intent: Intent
    ticket_title: str | None = None
    ticket_category: Category | None = None
    ticket_priority: Priority | None = None


class PolicyAnswer(BaseModel):
    answerable: bool
    answer: str
    cited_excerpts: list[int]


class LanguageModelError(Exception):
    """The provider failed or returned something unusable."""


class LanguageModel(Protocol):
    name: str

    async def classify(self, message: str) -> Classification: ...

    async def answer(self, question: str, excerpts: list[RetrievedChunk]) -> PolicyAnswer: ...


class OpenAILanguageModel:
    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        reasoning_effort: str | None = None,
        *,
        use_json_schema: bool = True,
    ) -> None:
        self._client = client
        self.name = model
        # Only send reasoning_effort for providers/models that accept it (OpenAI).
        self._options = {} if not reasoning_effort or reasoning_effort == "default" else {"reasoning_effort": reasoning_effort}
        self._use_json_schema = use_json_schema

    async def _structured[T: BaseModel](self, system: str, user: str, schema: type[T]) -> T:
        try:
            if self._use_json_schema:
                completion = await self._client.chat.completions.parse(
                    model=self.name,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    response_format=schema,
                    max_completion_tokens=1000,
                    **self._options,
                )
                parsed = completion.choices[0].message.parsed
                if parsed is None:
                    raise LanguageModelError("model returned no structured output")
                return parsed

            # Groq (e.g. llama-3.3-70b-versatile) uses JSON object mode rather than strict json_schema.
            json_instruction = (
                f"{system}\n\n"
                f"Respond with a single JSON object matching this JSON schema:\n"
                f"{json.dumps(schema.model_json_schema())}"
            )
            completion = await self._client.chat.completions.create(
                model=self.name,
                messages=[{"role": "system", "content": json_instruction}, {"role": "user", "content": user}],
                response_format={"type": "json_object"},
                max_completion_tokens=1000,
                **self._options,
            )
            content = completion.choices[0].message.content
            if not content:
                raise LanguageModelError("model returned no structured output")
            return schema.model_validate_json(content)
        except (OpenAIError, ValidationError) as error:
            raise LanguageModelError(type(error).__name__) from error

    async def classify(self, message: str) -> Classification:
        return await self._structured(prompts.CLASSIFIER_SYSTEM, prompts.classifier_input(message), Classification)

    async def answer(self, question: str, excerpts: list[RetrievedChunk]) -> PolicyAnswer:
        return await self._structured(prompts.ANSWER_SYSTEM, prompts.answer_input(question, excerpts), PolicyAnswer)


def extract_extractive_answer(chunk: RetrievedChunk) -> str:
    return f"From the {chunk.title}, section \"{chunk.section}\":\n\n{chunk.content}"


class OfflineLanguageModel:
    """Rule-based routing and extractive answers. No AI model is called.

    Used by the automated tests and when no API key is configured, and always labelled as such.
    """

    name = "offline-rules"

    async def classify(self, message: str) -> Classification:
        # Rules cannot judge topicality, so anything with no HR/IT vocabulary is refused.
        if check_scope(message) == "unknown":
            return Classification(intent="out_of_scope")
        if is_explicit_ticket_request(message):
            return Classification(intent="create_ticket")
        if (extract_employee_ids(message) and mentions_leave_balance(message)) or asks_own_leave_balance(message):
            return Classification(intent="leave_balance")
        return Classification(intent="policy_question")

    async def answer(self, question: str, excerpts: list[RetrievedChunk]) -> PolicyAnswer:
        wanted = set(terms(question))
        if not wanted or not excerpts:
            return PolicyAnswer(answerable=False, answer="", cited_excerpts=[])

        def score(item: tuple[int, RetrievedChunk]) -> tuple[float, float]:
            _, chunk = item
            heading = set(terms(chunk.section))
            body = set(terms(f"{chunk.title} {chunk.content}")) | heading
            coverage = len(wanted & body) / len(wanted)
            return coverage + 0.5 * len(wanted & heading) / len(wanted), chunk.similarity

        number, best = max(enumerate(excerpts, start=1), key=score)
        covered = wanted & set(terms(f"{best.title} {best.section} {best.content}"))
        if len(covered) / len(wanted) < 0.6:
            return PolicyAnswer(answerable=False, answer="", cited_excerpts=[])
        return PolicyAnswer(answerable=True, answer=extract_extractive_answer(best), cited_excerpts=[number])
