"""Split job postings and CVs into short text chunks for embedding."""

import re

MIN_CHARS = 15
SOFT_LIMIT = 300
MAX_CHARS = 500

_BULLET = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+")
_INLINE_BULLET = re.compile(r"\s[•·]\s")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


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
        for item in _INLINE_BULLET.split(_BULLET.sub("", line)):
            item = " ".join(item.split())
            pieces = _SENTENCE_END.split(item) if len(item) > SOFT_LIMIT else [item]
            for piece in pieces:
                for chunk in _cut(piece):
                    if len(chunk) >= MIN_CHARS and chunk not in seen:
                        seen.add(chunk)
                        chunks.append(chunk)
    return chunks
