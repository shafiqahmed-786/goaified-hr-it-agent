"""Input normalisation and output validation."""

import re

from app.guardrails.injection import normalise_for_matching

MAX_MESSAGE_CHARS = 1000

EMPLOYEE_ID = re.compile(r"\bE\d{3,6}\b")
_SPACED_ID = re.compile(r"(?<![\w.])[Ee][ -]?(\d{3,6})\b")
_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}
_WORD = "|".join(_DIGIT_WORDS)
_SPOKEN_ID = re.compile(rf"(?<![\w.])[Ee][ -]+((?:(?:{_WORD})[ -]*){{3,6}})(?!\w)", re.IGNORECASE)


def normalise_employee_ids(text: str) -> str:
    """Turn "e 102", "E-102" and dictated "E one zero two" into "E102"."""

    def from_words(match: re.Match[str]) -> str:
        words = re.findall(_WORD, match.group(1), re.IGNORECASE)
        trailing = " " if match.group(1).endswith(" ") else ""
        return "E" + "".join(_DIGIT_WORDS[word.lower()] for word in words) + trailing

    return _SPACED_ID.sub(r"E\1", _SPOKEN_ID.sub(from_words, text))


def normalise_message(text: str) -> str:
    cleaned = "".join(char for char in text if char in "\n\t" or char.isprintable())
    return normalise_employee_ids(normalise_for_matching(cleaned))


def extract_employee_ids(message: str) -> list[str]:
    return list(dict.fromkeys(EMPLOYEE_ID.findall(message)))


_SECRET_SHAPES = re.compile(
    r"\bsk-[A-Za-z0-9_-]{16,}|\bpostgres(?:ql)?://|\b[A-Z_]*(?:API_KEY|PASSWORD|SECRET|TOKEN)\s*=\s*\S+"
)
_LIST_MARKER = re.compile(r"^\s*\d{1,2}[.)]\s+", re.MULTILINE)
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")


def ungrounded_numbers(answer: str, evidence: list[str]) -> set[str]:
    """Numbers stated in the answer that appear nowhere in the evidence it is based on."""
    allowed = {number for text in evidence for number in _NUMBER.findall(text)}
    return set(_NUMBER.findall(_LIST_MARKER.sub("", answer))) - allowed


def leaks_internal_data(answer: str, markers: list[str]) -> bool:
    """True if the answer carries a prompt marker or something shaped like a credential."""
    return any(marker in answer for marker in markers) or bool(_SECRET_SHAPES.search(answer))
