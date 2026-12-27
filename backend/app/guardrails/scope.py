"""HR/IT domain restriction, plus the gate that guards the only write operation."""

import re
from typing import Literal

Scope = Literal["in_scope", "out_of_scope", "unknown"]


def _compile(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)


# Refused even when an HR/IT word appears ("write a poem about annual leave").
_ALWAYS_OUT = _compile(
    r"\b(?:write|compose|draft|generate|create|give)\b.{0,30}\b(?:poem|story|essay|song|lyrics|haiku|screenplay|novel)\b",
    r"\btell\b.{0,15}\bjoke\b",
    r"\b(?:should i|is it (?:a )?good (?:time|idea) to)\s+(?:invest|buy|sell)\b",
    r"\b(?:investment|trading|stock market)\s+(?:advice|tips?)\b",
    r"\bwhich\s+(?:stocks?|shares|crypto\w*|mutual funds?)\b",
    r"\b(?:write|implement|code|give me)\b.{0,30}\b(?:python|javascript|java|c\+\+|html|react)\b.{0,30}\b(?:code|function|program|script|app)\b",
    r"\b(?:leetcode|linked list|sorting algorithm|binary tree)\b",
)

_HELPDESK_TERMS = re.compile(
    r"\b(?:leaves?|holidays?|vacation|pto|time off|attendance|absen(?:t|ce)|sick|maternity|paternity|payroll|salary|"
    r"payslips?|compensation|bonus|stock options?|esops?|vesting|equity|reimburse\w*|expenses?|benefits?|insurance|"
    r"gratuity|provident fund|onboarding|offboarding|resign\w*|notice period|probation|appraisal|performance review|"
    r"training|hr|human resources|remote\w*|work(?:ing)? from (?:home|another country|abroad)|wfh|hybrid|polic(?:y|ies)|"
    r"manager|approv\w+|password|passcode|passphrase|vpn|log(?: ?in| ?on)|sign(?: ?in| ?on)|account|mfa|2fa|authenticator|"
    r"laptop|computer|device|assets?|monitor|keyboard|mouse|headset|charger|dock(?:ing)?|screen|printer|phone|software|"
    r"applications?|apps?|licen[cs]es?|access|install\w*|e-?mail|outlook|slack|wi-?fi|network|internet|server|"
    r"ticket|help ?desk|service desk|it (?:support|team|department)|incident|phishing|secur\w+|malware|virus|"
    r"encryption|employee|staff|E\d{3,6})\b",
    re.IGNORECASE,
)

_OFF_TOPIC = _compile(
    r"\b(?:cricket|football|ipl|world cup|movies?|films?|celebrit\w+|recipes?|horoscope|lottery|bitcoin|crypto\w*)\b",
    r"\b(?:capital of|who (?:won|invented|discovered)|how far is|tallest|largest (?:country|planet|ocean))\b",
    r"\b(?:what'?s|how'?s) the weather\b",
)


_LEAVE_WORD = re.compile(r"\b(?:leaves?|vacation|holidays?|pto|time off)\b", re.IGNORECASE)
_BALANCE_WORD = re.compile(r"\b(?:left|remaining|balances?|available|how many|how much)\b", re.IGNORECASE)
_PERSONAL_BALANCE = re.compile(
    r"\b(?:my (?:\w+ )?leave balances?|(?:leave|vacation|holidays?)\b.{0,25}\bdo i (?:still )?have(?: left| remaining)?"
    r"|(?:do i|have i)\b.{0,30}\b(?:left|remaining))\b",
    re.IGNORECASE,
)


def mentions_leave_balance(message: str) -> bool:
    """The words ask how much leave is left (says nothing about whose)."""
    return bool(_LEAVE_WORD.search(message) and _BALANCE_WORD.search(message))


def asks_own_leave_balance(message: str) -> bool:
    return bool(_LEAVE_WORD.search(message) and _PERSONAL_BALANCE.search(message))


def check_scope(message: str) -> Scope:
    if any(pattern.search(message) for pattern in _ALWAYS_OUT):
        return "out_of_scope"
    if _HELPDESK_TERMS.search(message):
        return "in_scope"
    if any(pattern.search(message) for pattern in _OFF_TOPIC):
        return "out_of_scope"
    return "unknown"


_TICKET_REQUEST = re.compile(
    r"\b(?:create|raise|open|file|log|submit|book|generate|make)\b[^.?!]{0,60}\b(?:ticket|incident|support request|helpdesk request)\b"
    r"|\bi\s+(?:need|want|would like)\s+(?:an?\s+)?(?:\w+\s+){0,2}ticket\b",
    re.IGNORECASE,
)
_INFORMATIONAL = re.compile(r"^\s*(?:how|what|where|when|why|who|which|is|are|do|does|did)\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:don'?t|do not|never|without)\b[^.?!]{0,25}\b(?:creat\w+|rais\w+|open\w*|fil\w+|log\w*|ticket)", re.IGNORECASE)


def is_explicit_ticket_request(message: str) -> bool:
    """True only when the user's own words ask for a ticket. A model cannot trigger the write alone."""
    for sentence in re.split(r"(?<=[.?!])\s+", message):
        if _TICKET_REQUEST.search(sentence) and not (_INFORMATIONAL.match(sentence) or _NEGATED.search(sentence)):
            return True
    return False
