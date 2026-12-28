"""Split job postings and CVs into short text chunks for embedding."""

import re

MIN_CHARS = 15
SOFT_LIMIT = 300
MAX_CHARS = 500

_BULLET = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_HEADING_WORDS = 5
_WORDS_ONLY = re.compile(r"[^\W\d_]+(?:[\s&/-]+[^\W\d_]+)*")


def is_heading(text: str) -> bool:
    """A section title such as "TECHNICAL SKILLS" or "What you will bring:"."""
    if len(text.split()) > _HEADING_WORDS:
        return False
    if text.endswith(":"):
        return True
    return text.isupper() and _WORDS_ONLY.fullmatch(text) is not None


def _cut(text: str) -> list[str]:
    parts = []
    while len(text) > MAX_CHARS:
        at = text.rfind(" ", 0, MAX_CHARS + 1)
        if at <= 0:
            at = MAX_CHARS
        parts.append(text[:at].strip())
        text = text[at:].strip()
    parts.append(text)
    return parts


def split_into_chunks(text: str) -> list[str]:
    chunks: list[str] = []
    seen: set[str] = set()
    for line in text.splitlines():
        item = " ".join(_BULLET.sub("", line).split())
        pieces = _SENTENCE_END.split(item) if len(item) > SOFT_LIMIT else [item]
        for piece in pieces:
            for chunk in _cut(piece):
                if len(chunk) >= MIN_CHARS and chunk not in seen and not is_heading(chunk):
                    seen.add(chunk)
                    chunks.append(chunk)
    return chunks
