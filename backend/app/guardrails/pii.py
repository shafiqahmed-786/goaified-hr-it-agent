"""Reusable redaction of obvious personal identifiers and secrets.

Used on everything leaving the agent (answers, source excerpts, transcripts) and, for data
minimisation, on text before it is sent to the model or stored in a ticket.
"""

import re
from collections import Counter
from collections.abc import Callable


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def _is_card(match: re.Match[str]) -> bool:
    text = match.group()
    digits = re.sub(r"\D", "", text)
    grouped = re.fullmatch(r"\d{4}([ -])\d{4}\1\d{4}\1\d{4}", text) is not None
    return grouped or (13 <= len(digits) <= 19 and _luhn_ok(digits))


Accept = Callable[[re.Match[str]], bool]

# Order matters: the more specific shapes run before the generic digit ones.
_PATTERNS: tuple[tuple[str, re.Pattern[str], Accept | None], ...] = (
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), None),
    ("SECRET", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}|\bpostgres(?:ql)?://[^\s\"']+|\bBearer\s+[A-Za-z0-9._-]{16,}"), None),
    (
        "SECRET",
        # "my password is Tr0ub4dor" - the value must contain a digit or symbol, so that
        # "my password is not working" is left alone.
        re.compile(r"(?i)(?<=\bpassword is )(?=\S*[\d@#$%^&*])\S{4,}|(?<=\bpassword: )(?=\S*[\d@#$%^&*])\S{4,}"
                   r"|(?<=\botp is )\d{4,8}|(?<=\bpin is )\d{4,8}"),
        None,
    ),
    ("PHONE", re.compile(r"(?<![\w+])\+\d{1,3}(?:[ -]?\(?\d{2,5}\)?){2,4}(?!\w)"), None),
    ("CARD", re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])"), _is_card),
    ("AADHAAR", re.compile(r"(?<![\w-])\d{4}[ -]?\d{4}[ -]?\d{4}(?![\w-])"), None),
    ("PAN", re.compile(r"(?<!\w)[A-Za-z]{5}\d{4}[A-Za-z](?!\w)"), None),
    ("SSN", re.compile(r"(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])"), None),
    ("PASSPORT", re.compile(r"(?<!\w)[A-PR-WY]\d{7}(?!\w)"), None),
    (
        "PHONE",
        re.compile(
            r"(?<![\w-])(?:0?[6-9]\d{4}[ -]?\d{5}"  # Indian mobile
            r"|(?:\(\d{3}\)\s?|\d{3}[-. ])\d{3}[-. ]\d{4}"  # North American
            r"|\d{10,11})(?![\w-])"
        ),
        None,
    ),
)


def redact(text: str) -> tuple[str, dict[str, int]]:
    """Return the redacted text and a count of what was replaced, by type."""
    counts: Counter[str] = Counter()
    for label, pattern, accept in _PATTERNS:

        def replace(match: re.Match[str], label: str = label, accept: Accept | None = accept) -> str:
            if accept is not None and not accept(match):
                return match.group()
            counts[label] += 1
            return f"[REDACTED_{label}]"

        text = pattern.sub(replace, text)
    return text, dict(counts)
