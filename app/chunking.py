"""Split job postings and CVs into short text chunks for embedding."""

import re

MIN_CHARS = 15
SOFT_LIMIT = 300
MAX_CHARS = 500

_BULLET = re.compile(r"^\s*(?:[-*•·▪–✓]|o(?=\s)|\d+[.)])\s+")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_HEADING_WORDS = 5
# A line that stops well before the edge of the page was ended on purpose.
_WRAPPED_CHARS = 60
_WRAPPED_SHARE = 0.85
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


def _unwrap(text: str) -> list[str]:
    """Lines of the text, with sentences that a PDF broke over several lines joined again."""
    raw_lines = text.splitlines()
    page_width = max((len(" ".join(raw.split())) for raw in raw_lines), default=0)
    edge = max(_WRAPPED_CHARS, page_width * _WRAPPED_SHARE)
    lines: list[str] = []
    last = ""
    for raw in raw_lines:
        line = " ".join(raw.split())
        ended = last.endswith((".", "!", "?", ":", ";"))
        goes_on = last.endswith(",") or (line[:2].strip().islower() and not ended)
        starts_new = not line or is_heading(line) or _BULLET.match(raw)
        if goes_on and len(last) >= edge and not starts_new:
            lines[-1] = f"{lines[-1]} {line}"
        else:
            lines.append(line)
        last = line
    return lines


def split_into_chunks(text: str, *, from_pdf: bool = False) -> list[str]:
    """Text from a PDF has its wrapped lines joined; in pasted text every line stands alone."""
    chunks: list[str] = []
    seen: set[str] = set()
    for line in _unwrap(text) if from_pdf else text.splitlines():
        item = " ".join(_BULLET.sub("", line).split())
        pieces = _SENTENCE_END.split(item) if len(item) > SOFT_LIMIT else [item]
        for piece in pieces:
            for chunk in _cut(piece):
                if len(chunk) >= MIN_CHARS and chunk not in seen and not is_heading(chunk):
                    seen.add(chunk)
                    chunks.append(chunk)
    return chunks
