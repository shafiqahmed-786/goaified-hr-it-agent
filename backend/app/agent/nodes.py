"""Graph node implementations."""

import logging
import re
from typing import Any

import asyncpg
from openai import OpenAIError

from app.agent import prompts
from app.agent.state import AgentState
from app.guardrails import pii
from app.guardrails.injection import detect_injection
from app.guardrails.scope import check_scope, is_explicit_ticket_request, mentions_leave_balance
from app.guardrails.validation import (
    MAX_MESSAGE_CHARS,
    extract_employee_ids,
    leaks_internal_data,
    normalise_message,
    ungrounded_numbers,
)
from app.models.schemas import Source, ToolCall
from app.rag.retrieval import Retriever, RetrievedChunk
from app.services.llm import (
    Classification,
    LanguageModel,
    LanguageModelError,
    extract_extractive_answer,
)
from app.services.mcp_client import EmployeeNotFoundError, McpToolClient, ToolCallError

logger = logging.getLogger(__name__)

ASK_FOR_EMPLOYEE_ID = "Please include your employee ID, for example: How many leave days does E102 have left?"
ONE_EMPLOYEE_AT_A_TIME = "I can look up one employee at a time. Which employee ID do you mean?"

_CATEGORY_HINTS = (
    ("security", r"phishing|malware|virus|breach|stolen|suspicious"),
    ("network", r"vpn|wi-?fi|network|internet|connect"),
    ("access", r"password|log ?in|sign ?in|access|account|locked|mfa|authenticator"),
    ("hardware", r"laptop|monitor|keyboard|mouse|headset|charger|screen|printer|device|battery"),
    ("software", r"software|application|app\b|install|licen[cs]e|crash|outlook"),
)


def _infer_category(message: str) -> str:
    return next((name for name, pattern in _CATEGORY_HINTS if re.search(pattern, message, re.I)), "other")


def _infer_priority(message: str) -> str:
    if re.search(r"\b(lost|stolen|phishing|breach|malware)\b", message, re.I):
        return "critical"
    if re.search(r"\b(urgent|asap|cannot work|can't work|blocked|completely)\b", message, re.I):
        return "high"
    return "medium"


def _ticket_title(message: str) -> str:
    """The user's description of the problem, without the sentence that asks for the ticket."""
    sentences = [part for part in re.split(r"(?<=[.?!])\s+", message) if part]
    problem = [part for part in sentences if not is_explicit_ticket_request(part)]
    # Prefer the sentence about the problem over one that only carried (now redacted) personal details.
    title = min(problem or sentences, key=lambda part: part.count("[REDACTED_")).strip().rstrip(".?!")
    return title[:117] + "..." if len(title) > 120 else title


def _days(value: float) -> str:
    return f"{value:g}"


class AgentNodes:
    def __init__(self, llm: LanguageModel, retriever: Retriever, tools: McpToolClient) -> None:
        self.llm = llm
        self.retriever = retriever
        self.tools = tools

    # --- guardrails on the way in -------------------------------------------------

    async def validate_input(self, state: AgentState) -> dict[str, Any]:
        message = normalise_message(state["raw_message"])
        update: dict[str, Any] = {"message": message, "trace": ["validate_input"]}
        if not message:
            update |= {"status": "invalid", "answer": "Please type or say a question."}
        elif len(message) > MAX_MESSAGE_CHARS:
            update |= {"status": "invalid", "answer": f"Please keep questions under {MAX_MESSAGE_CHARS} characters."}
        return update

    async def detect_injection(self, state: AgentState) -> dict[str, Any]:
        rule = detect_injection(state["message"])
        if rule:
            # The matched rule is logged for operators and never shown to the user.
            logger.warning("blocked input", extra={"request_id": state["request_id"], "rule": rule})
            return {"status": "blocked", "trace": ["detect_injection"]}
        return {"trace": ["detect_injection"]}

    async def check_scope(self, state: AgentState) -> dict[str, Any]:
        update: dict[str, Any] = {"trace": ["check_scope"]}
        if check_scope(state["message"]) == "out_of_scope":
            update["status"] = "out_of_scope"
        return update

    async def classify_intent(self, state: AgentState) -> dict[str, Any]:
        safe_message, _ = pii.redact(state["message"])
        employee_ids = extract_employee_ids(state["message"])  # from the user's words, never the model
        update: dict[str, Any] = {
            "safe_message": safe_message,
            "employee_ids": employee_ids,
            "trace": ["classify_intent"],
        }
        # Decided by code, before any model call: never look up several people's records at once.
        if len(employee_ids) > 1 and mentions_leave_balance(state["message"]):
            return update | {"status": "needs_info", "answer": ONE_EMPLOYEE_AT_A_TIME}
        try:
            result = await self.llm.classify(safe_message)
        except LanguageModelError:
            logger.exception("classification failed", extra={"request_id": state["request_id"]})
            return update | {"status": "error"}  # fail closed: no tool runs on an unclassified message

        if result.intent == "unsafe":
            logger.warning("model flagged input", extra={"request_id": state["request_id"], "rule": "model"})
            return update | {"status": "blocked"}
        if result.intent == "out_of_scope":
            return update | {"status": "out_of_scope"}
        if result.intent == "create_ticket" and not is_explicit_ticket_request(state["message"]):
            result = Classification(intent="policy_question")  # write gate
        if result.intent == "leave_balance" and len(employee_ids) != 1:
            question = ASK_FOR_EMPLOYEE_ID if not employee_ids else ONE_EMPLOYEE_AT_A_TIME
            return update | {"status": "needs_info", "answer": question}
        return update | {"classification": result}

    # --- retrieval and tools ------------------------------------------------------

    async def retrieve_policy(self, state: AgentState) -> dict[str, Any]:
        update: dict[str, Any] = {"trace": ["retrieve_policy"]}
        try:
            excerpts = await self.retriever.search(state["safe_message"])
            if not excerpts and await self.retriever.chunk_count() == 0:
                logger.error("policy index is empty", extra={"request_id": state["request_id"]})
                return update | {"status": "error"}
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OpenAIError, OSError, TimeoutError):
            logger.exception("retrieval failed", extra={"request_id": state["request_id"]})
            return update | {"status": "error"}
        return update | {"excerpts": excerpts}

    async def lookup_leave_balance(self, state: AgentState) -> dict[str, Any]:
        arguments = {"employee_id": state["employee_ids"][0]}
        update: dict[str, Any] = {"trace": ["lookup_leave_balance"]}
        try:
            result = await self.tools.call("get_leave_balance", arguments)
        except EmployeeNotFoundError:
            call = ToolCall(name="get_leave_balance", status="not_found", arguments=arguments)
            answer = f"I couldn't find an employee record for {arguments['employee_id']}. Please check the ID."
            return update | {"tool_calls": [call], "status": "needs_info", "answer": answer}
        except ToolCallError:
            call = ToolCall(name="get_leave_balance", status="error", arguments=arguments)
            return update | {"tool_calls": [call], "status": "error"}
        call = ToolCall(name="get_leave_balance", status="success", arguments=arguments)
        return update | {"tool_calls": [call], "tool_result": result}

    async def create_ticket(self, state: AgentState) -> dict[str, Any]:
        classification = state["classification"]
        message = state["safe_message"]  # PII never reaches the ticket table
        title = pii.redact(classification.ticket_title or "")[0].strip() or _ticket_title(message)
        arguments: dict[str, str] = {
            "title": title[:120] if len(title) >= 3 else "Helpdesk request",
            "description": message,
            "category": classification.ticket_category or _infer_category(message),
            "priority": classification.ticket_priority or _infer_priority(message),
        }
        if len(state["employee_ids"]) == 1:
            arguments["employee_id"] = state["employee_ids"][0]
        update: dict[str, Any] = {"trace": ["create_ticket"]}
        try:
            result = await self.tools.call("create_ticket", arguments)
        except EmployeeNotFoundError:
            call = ToolCall(name="create_ticket", status="not_found", arguments=arguments)
            answer = f"I couldn't find employee {arguments['employee_id']}, so no ticket was created."
            return update | {"tool_calls": [call], "status": "needs_info", "answer": answer}
        except ToolCallError:
            call = ToolCall(name="create_ticket", status="error", arguments=arguments)
            return update | {"tool_calls": [call], "status": "error"}
        call = ToolCall(name="create_ticket", status="success", arguments=arguments)
        return update | {"tool_calls": [call], "tool_result": result | arguments}

    # --- response and guardrails on the way out ----------------------------------

    async def generate_response(self, state: AgentState) -> dict[str, Any]:
        update: dict[str, Any] = {"trace": ["generate_response"], "answer_type": "none", "sources": []}
        status = state.get("status")
        if status:
            fixed = {
                "blocked": prompts.BLOCKED,
                "out_of_scope": prompts.OUT_OF_SCOPE,
                "error": prompts.SERVICE_ERROR,
            }
            return update | {"answer": fixed.get(status) or state["answer"]}

        intent = state["classification"].intent
        if intent == "leave_balance":
            # Composed from the tool result by code: employee data is never sent to the model.
            record = state["tool_result"]
            answer = (
                f"{record['employee_id']} has {_days(record['remaining_leave_days'])} of "
                f"{_days(record['annual_leave_entitlement'])} annual leave days remaining."
            )
            return update | {"status": "answered", "answer_type": "employee_record", "answer": answer}
        if intent == "create_ticket":
            ticket = state["tool_result"]
            answer = (
                f"Ticket {ticket['ticket_id']} has been created.\n\n- Title: {ticket['title']}\n"
                f"- Category: {ticket['category']}\n- Priority: {ticket['priority']}\n- Status: {ticket['status']}"
            )
            return update | {"status": "answered", "answer_type": "ticket", "answer": answer}
        return update | await self._answer_from_policy(state)

    async def _answer_from_policy(self, state: AgentState) -> dict[str, Any]:
        excerpts = state.get("excerpts", [])
        unanswerable = {"status": "unanswerable", "answer": prompts.UNANSWERABLE}
        if not excerpts:
            return unanswerable
        try:
            result = await self.llm.answer(state["safe_message"], excerpts)
        except LanguageModelError:
            logger.exception("answer generation failed", extra={"request_id": state["request_id"]})
            return {"status": "error", "answer": prompts.SERVICE_ERROR}
        # Citations are built from retrieved rows. An ID the model invents is simply dropped.
        cited = [excerpts[n - 1] for n in dict.fromkeys(result.cited_excerpts) if 1 <= n <= len(excerpts)]
        if not result.answerable or not cited or not result.answer.strip():
            return unanswerable
        return {
            "status": "answered",
            "answer_type": "policy",
            "answer": result.answer.strip(),
            "sources": [_to_source(chunk) for chunk in cited],
        }

    async def validate_output(self, state: AgentState) -> dict[str, Any]:
        update: dict[str, Any] = {"trace": ["validate_output"]}
        answer = state["answer"]
        if leaks_internal_data(answer, [prompts.CANARY, "<policy_excerpt", "<user_message"]):
            logger.error("output blocked", extra={"request_id": state["request_id"], "rule": "leak"})
            return update | {"status": "blocked", "answer_type": "none", "answer": prompts.BLOCKED, "sources": []}
        if state["answer_type"] == "policy":
            sources = {(source.source, source.section) for source in state["sources"]}
            cited = [c for c in state["excerpts"] if (c.source, c.section) in sources]
            evidence = [f"{chunk.section} {chunk.content}" for chunk in cited] + [state["safe_message"]]
            if ungrounded_numbers(answer, evidence):
                # Fall back to the policy's own words rather than show a figure it does not contain.
                logger.warning("ungrounded figure", extra={"request_id": state["request_id"], "rule": "grounding"})
                update |= {"answer": extract_extractive_answer(cited[0]), "sources": [_to_source(cited[0])]}
        return update

    async def redact_pii(self, state: AgentState) -> dict[str, Any]:
        answer, counts = pii.redact(state["answer"])
        sources = [s.model_copy(update={"excerpt": pii.redact(s.excerpt)[0]}) for s in state["sources"]]
        # Report what was removed from the user's own message too, so the UI can say so.
        for label, count in pii.redact(state.get("message", ""))[1].items():
            counts[label] = counts.get(label, 0) + count
        return {"answer": answer, "sources": sources, "redactions": counts, "trace": ["redact_pii"]}

    async def finalize(self, state: AgentState) -> dict[str, Any]:
        intent = state.get("classification")
        logger.info(
            "request completed",
            extra={
                "request_id": state["request_id"],
                "channel": state["channel"],
                "status": state["status"],
                "intent": intent.intent if intent else None,
            },
        )
        return {"trace": ["finalize"]}


def _to_source(chunk: RetrievedChunk) -> Source:
    return Source(
        source=chunk.source,
        section=chunk.section,
        title=chunk.title,
        excerpt=chunk.content,
        similarity=round(chunk.similarity, 3),
    )
