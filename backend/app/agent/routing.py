"""Conditional edges. Every path ends in generate_response, so output checks cannot be skipped."""

from app.agent.state import AgentState


def continue_unless_decided(next_node: str):
    """Go to next_node, or straight to the response once a refusal or error has set the status."""

    def route(state: AgentState) -> str:
        return "generate_response" if state.get("status") else next_node

    return route


def route_by_intent(state: AgentState) -> str:
    if state.get("status"):
        return "generate_response"
    return {
        "policy_question": "retrieve_policy",
        "leave_balance": "lookup_leave_balance",
        "create_ticket": "create_ticket",
    }[state["classification"].intent]
