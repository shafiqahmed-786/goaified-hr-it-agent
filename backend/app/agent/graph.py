"""The LangGraph StateGraph and the single entry point that both text and voice use."""

import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.nodes import AgentNodes
from app.agent.routing import continue_unless_decided, route_by_intent
from app.agent.state import AgentState
from app.models.schemas import ChatResponse, Channel


def build_graph(nodes: AgentNodes) -> CompiledStateGraph:
    graph = StateGraph(AgentState)
    for name in (
        "validate_input",
        "detect_injection",
        "check_scope",
        "classify_intent",
        "retrieve_policy",
        "lookup_leave_balance",
        "create_ticket",
        "generate_response",
        "validate_output",
        "redact_pii",
        "finalize",
    ):
        graph.add_node(name, getattr(nodes, name))

    graph.add_edge(START, "validate_input")
    for source, target in (
        ("validate_input", "detect_injection"),
        ("detect_injection", "check_scope"),
        ("check_scope", "classify_intent"),
    ):
        graph.add_conditional_edges(source, continue_unless_decided(target), [target, "generate_response"])
    graph.add_conditional_edges(
        "classify_intent",
        route_by_intent,
        ["retrieve_policy", "lookup_leave_balance", "create_ticket", "generate_response"],
    )
    for tool_node in ("retrieve_policy", "lookup_leave_balance", "create_ticket"):
        graph.add_edge(tool_node, "generate_response")
    graph.add_edge("generate_response", "validate_output")
    graph.add_edge("validate_output", "redact_pii")
    graph.add_edge("redact_pii", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


class HelpdeskAgent:
    def __init__(self, nodes: AgentNodes) -> None:
        self.graph = build_graph(nodes)
        self.model = nodes.llm.name

    async def run(self, message: str, *, channel: Channel) -> ChatResponse:
        state = await self.graph.ainvoke(
            {"request_id": uuid.uuid4().hex[:12], "channel": channel, "raw_message": message, "trace": []}
        )
        return ChatResponse(
            request_id=state["request_id"],
            channel=channel,
            status=state["status"],
            answer_type=state["answer_type"],
            answer=state["answer"],
            sources=state["sources"],
            tool_calls=_redacted_tool_calls(state),
            trace=state["trace"],
            redactions=state["redactions"],
            model=self.model,
        )


def _redacted_tool_calls(state: AgentState):
    # Tool arguments are built from already-redacted text; only the description is long enough to omit.
    return [
        call.model_copy(update={"arguments": {k: v for k, v in call.arguments.items() if k != "description"}})
        for call in state.get("tool_calls", [])
    ]
