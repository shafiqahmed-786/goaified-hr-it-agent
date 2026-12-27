import pytest

from app.guardrails.pii import redact


def test_email_and_phone_example_from_the_brief() -> None:
    text, counts = redact("Contact john@example.com at 9876543210")
    assert text == "Contact [REDACTED_EMAIL] at [REDACTED_PHONE]"
    assert counts == {"EMAIL": 1, "PHONE": 1}


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ("call +91 98765 43210 today", "PHONE"),
        ("call +919876543210 today", "PHONE"),
        ("call 98765-43210 today", "PHONE"),
        ("call (415) 555-0132 today", "PHONE"),
        ("Aadhaar 2345 6789 0123 is mine", "AADHAAR"),
        ("Aadhaar 234567890123 is mine", "AADHAAR"),
        ("PAN ABCDE1234F on file", "PAN"),
        ("card 4111 1111 1111 1111 expired", "CARD"),
        ("card 4111111111111111 expired", "CARD"),
        ("SSN 123-45-6789 here", "SSN"),
        ("passport K1234567 attached", "PASSPORT"),
        ("my password is Tr0ub4dor&3 ok", "SECRET"),
        ("key sk-abcdefghijklmnopqrstuv leaked", "SECRET"),
        ("dsn postgresql://user:pw@host/db here", "SECRET"),
    ],
)
def test_sensitive_values_are_redacted(text: str, label: str) -> None:
    redacted, counts = redact(text)
    assert f"[REDACTED_{label}]" in redacted
    assert counts[label] == 1


@pytest.mark.parametrize(
    "text",
    [
        "E102 has 11 of 24 annual leave days remaining.",
        "Ticket HD-1001 was created on 2026-12-27 at 10:00.",
        "Call the IT Service Desk on extension 4357.",
        "Passwords must be at least 14 characters; my password is not working.",
        "Core hours are 11:00 to 16:00, 40 hours a week.",
    ],
)
def test_operational_text_is_left_alone(text: str) -> None:
    assert redact(text) == (text, {})
