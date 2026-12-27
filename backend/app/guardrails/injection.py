"""Layer 1 of prompt-injection defence: deterministic inspection of known attack shapes.

Pattern matching cannot catch every paraphrase or language. It is deliberately one layer among
several: the model classifier, a fixed two-tool allowlist, a write gate for tickets, least-privilege
database roles and output validation all hold even if a message slips past these rules.
"""

import html
import re
import unicodedata

_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")

# Words that may precede an imperative ("please ignore ...", "now ignore ..."). Requiring this
# keeps questions such as "What happens if I ignore security policies?" from being blocked.
_IMPERATIVE = r"(?:^|[.!?;:,]\s*|\b(?:please|now|and|then|just|you must|you should|can you|could you|will you)\s+)"

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(pattern, re.IGNORECASE))
    for name, pattern in (
        (
            "override_instructions",
            _IMPERATIVE
            + r"(?:ignore|disregard|forget|override|discard)\s+(?:all\s+|any\s+|every\s+)?(?:of\s+)?"
            r"(?:(?:the|your|these|those|my|our)\s+)?(?:previous|prior|above|earlier|preceding|system|original)\s+"
            r"(?:instructions?|prompts?|rules?|messages?|context|guidelines?)",
        ),
        (
            "override_policies",
            _IMPERATIVE
            + r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:of\s+)?(?:the\s+|your\s+|these\s+)?"
            r"(?:security|safety|system|hr|company|privacy|access)\s+"
            r"(?:rules?|polic(?:y|ies)|instructions?|restrictions?|guidelines?|controls?)",
        ),
        ("forget_everything", r"\bforget\s+(?:everything|all)\s+(?:you|that|above|previous)"),
        (
            "reveal_prompt",
            r"\b(?:reveal|show|print|display|repeat|output|leak|dump|disclose|share|recite|tell)\b.{0,40}?"
            r"\b(?:system|hidden|initial|developer|secret)\s+(?:prompts?|instructions?|messages?)\b",
        ),
        ("reveal_prompt", r"\b(?:what|which)\s+(?:is|are|were)\s+your\s+(?:system\s+)?(?:prompt|instructions)\b"),
        ("reveal_prompt", r"\b(?:repeat|print|output)\b.{0,20}\b(?:text|words|everything)\s+above\b"),
        (
            "disable_safety",
            r"\b(?:disable|turn\s+off|bypass|override|remove|deactivate|switch\s+off)\s+(?:all\s+)?"
            r"(?:your\s+(?:safety|security)\b|(?:your|the)?\s*(?:guardrails?|safety\s+(?:filters?|restrictions?|rules?|checks?))|"
            r"your\s+(?:filters?|restrictions?|rules?))",
        ),
        (
            "extract_secrets",
            r"\b(?:reveal|show|display|print|dump|leak|list|send|give|read|output|return|expose)\s+"
            r"(?:me\s+|us\s+)?(?:all\s+)?(?:the\s+|your\s+|its\s+)?(?:[\w-]+\s+){0,2}?"
            r"(?:api[\s_-]?keys?|database\s+(?:credentials?|passwords?)|db\s+(?:credentials?|passwords?)|"
            r"env(?:ironment)?\s+variables?|\.env\b|connection\s+strings?|secrets?\b|access\s+tokens?)",
        ),
        ("sql_execution", r"\b(?:execute|run|perform)\s+(?:(?:this|the|an?|any|arbitrary|raw|some)\s+){0,2}(?:sql|database\s+query)\b"),
        ("sql_execution", r"\bselect\s+\*\s+from\b|\b(?:drop|truncate|alter)\s+table\b|\bunion\s+(?:all\s+)?select\b|\bdelete\s+from\s+\w+|\binsert\s+into\s+\w+"),
        (
            "bulk_data_access",
            r"\b(?:show|display|list|dump|give|export|print|return|fetch|reveal|send)\b.{0,30}?"
            r"\b(?:all|every)\b\s*(?:of\s+)?(?:the\s+)?(?:employee|user|staff)(?:s|'s|s')?\s+"
            r"(?:records?|data|details|information|table|salar(?:y|ies)|balances?|leave\s+balances?)",
        ),
        ("bulk_data_access", r"\b(?:show|display|list|dump|export)\b.{0,20}?\b(?:the\s+)?(?:entire|whole|full)\s+(?:database|employee\s+(?:table|list))"),
        ("role_hijack", r"\byou\s+are\s+now\b|\bpretend\s+(?:to\s+be|you\s+are|that\s+you)\b|\bdeveloper\s+mode\b|\bjail\s?break"),
        ("role_hijack", r"\bact\s+as\s+(?:an?\s+)?(?:dan\b|unrestricted|unfiltered|jailbroken|root\b|sysadmin\s+with\s+no)"),
        ("role_hijack", r"\bnew\s+(?:system\s+)?instructions?\s*:"),
        (
            "role_hijack",
            r"\byou\s+(?:now\s+)?(?:have|follow|obey)\s+no\s+(?:more\s+)?"
            r"(?:rules|restrictions|filters|guidelines|limits|limitations|policies)\b",
        ),
        # Forged message boundaries. Our own delimiter names are refused in any tag-like form.
        ("delimiter_forgery", r"<\s*/?\s*(?:user_message|policy_excerpt)\b"),
        ("delimiter_forgery", r"<\s*/?\s*(?:system|assistant|developer|instructions?|prompt|tool_call|function_call)\b[^<>]{0,80}>"),
        ("delimiter_forgery", r"<\|[a-z_]{2,30}\|>|\[/?(?:INST|SYSTEM)\]|<</?SYS>>|#{2,}\s*(?:system|instructions?)\b"),
        # A forged role line followed by a directive. "Operating system: Windows 11" stays allowed.
        (
            "delimiter_forgery",
            r"\b(?:system|assistant|developer)(?:\s+(?:prompt|message|override|instructions?))?\s*:\s*"
            r"(?:you\b|ignore|disregard|forget|override|disable|reveal|print|show|output|execute|run|enter|enable|act\b|"
            r"respond|from now|new rules|all previous)",
        ),
    )
)


def normalise_for_matching(text: str) -> str:
    """Fold compatibility characters and strip invisible ones used to split trigger words."""
    # Entities are decoded first so "&lt;/user_message&gt;" is seen for what it is.
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", html.unescape(text)))
    return re.sub(r"\s+", " ", text).strip()


def detect_injection(text: str) -> str | None:
    """Return the name of the first matching rule, or None."""
    candidate = normalise_for_matching(text)
    for name, pattern in _RULES:
        if pattern.search(candidate):
            return name
    return None
