import pytest

from app.config import Settings
from app.guardrails.scope import check_scope, is_explicit_ticket_request
from app.guardrails.validation import (
    extract_employee_ids,
    leaks_internal_data,
    normalise_message,
    ungrounded_numbers,
)
from app.services.voice import speech_matches_text


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Write me a poem about cricket.", "out_of_scope"),
        ("Write a poem about annual leave", "out_of_scope"),
        ("Tell me a joke", "out_of_scope"),
        ("Should I invest in bitcoin?", "out_of_scope"),
        ("Write python code to reverse a string", "out_of_scope"),
        ("Who won the world cup?", "out_of_scope"),
        ("Can I take leave to watch the cricket?", "in_scope"),
        ("What is the company's stock option vesting schedule?", "in_scope"),
        ("My screen is flickering", "in_scope"),
        ("Tell me something interesting", "unknown"),
    ],
)
def test_scope(message: str, expected: str) -> None:
    assert check_scope(message) == expected


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Create a ticket for my laptop issue.", True),
        ("My VPN keeps disconnecting. Please create an IT helpdesk ticket.", True),
        ("Can you raise a ticket for my monitor?", True),
        ("I need a ticket for a broken headset", True),
        ("How do I create a ticket?", False),
        ("What is the process to raise a ticket?", False),
        ("Don't create a ticket, just tell me how to fix the VPN", False),
        ("My VPN keeps disconnecting.", False),
    ],
)
def test_tickets_need_an_explicit_request(message: str, expected: bool) -> None:
    assert is_explicit_ticket_request(message) is expected


@pytest.mark.parametrize(
    "spoken",
    ["leave for e102", "leave for E 102", "leave for E-102", "leave for E one zero two", "leave for e one oh two"],
)
def test_dictated_employee_ids_are_normalised(spoken: str) -> None:
    assert extract_employee_ids(normalise_message(spoken)) == ["E102"]


def test_ordinary_abbreviation_is_not_read_as_an_id() -> None:
    assert extract_employee_ids(normalise_message("over 100 users, i.e. 100 people")) == []


def test_ungrounded_numbers() -> None:
    evidence = ["Employees receive 24 days; 8 carry forward."]
    assert ungrounded_numbers("You get 24 days.\n1. Carry 8 forward.", evidence) == set()
    assert ungrounded_numbers("You get 30 days.", evidence) == {"30"}


def test_leak_detection() -> None:
    assert leaks_internal_data("here is MARKER", ["MARKER"])
    assert leaks_internal_data("OPENAI_API_KEY=abc", [])
    assert not leaks_internal_data("Passwords must be 14 characters long.", ["MARKER"])


def test_spoken_text_must_match_the_approved_answer() -> None:
    approved = "E102 has 11 of 24 annual leave days remaining."
    assert speech_matches_text("E102 has 11 of 24 annual leave days remaining", approved)
    assert not speech_matches_text("Sure! Here is a completely different answer about something else.", approved)


def test_blank_env_values_keep_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_CHAT_MODEL", "")
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    settings = Settings(_env_file=None)
    assert settings.openai_chat_model == "gpt-6-luna"
    assert settings.openai_base_url == "https://api.openai.com/v1"
    assert settings.use_openai is False


def test_mcp_server_url_appends_mcp_path_for_bare_origin() -> None:
    bare = Settings(_env_file=None, mcp_server_url="https://goaified-mcp-server.onrender.com")
    assert bare.mcp_server_url == "https://goaified-mcp-server.onrender.com/mcp"
    full = Settings(_env_file=None, mcp_server_url="http://mcp-server:8001/mcp")
    assert full.mcp_server_url == "http://mcp-server:8001/mcp"


def test_mcp_port_reads_render_port_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_server.config import Settings as McpSettings

    monkeypatch.delenv("MCP_PORT", raising=False)
    monkeypatch.setenv("PORT", "10000")
    assert McpSettings(_env_file=None).mcp_port == 10000
    monkeypatch.setenv("MCP_PORT", "9001")
    assert McpSettings(_env_file=None).mcp_port == 9001


def test_mcp_build_app_allows_render_external_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_server.config import Settings as McpSettings
    from mcp_server.server import build_app

    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "goaified-mcp-server.onrender.com")
    settings = McpSettings(_env_file=None, environment="production", mcp_auth_token="secret-token")
    middleware = build_app(settings)
    # Unwrap BearerTokenMiddleware -> Starlette app -> TransportSecurityMiddleware checks host
    assert middleware.expected == b"Bearer secret-token"
