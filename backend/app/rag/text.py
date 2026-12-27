"""Small lexical helpers shared by the offline embedder and offline answerer."""

import re

_STOPWORDS = frozenset(
    "a an and are as at be been but by can could company company's did do does for from get got has have how i if in "
    "into is it its me my of on or our policy process procedure should so tell that the their them then there these "
    "they this to us was we what when where which who why will with would you your about any please need want "
    "many much".split()
)


def stem(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def terms(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9']+", text.lower())
    return [stem(word.removesuffix("'s")) for word in words if word not in _STOPWORDS and len(word) > 1]
