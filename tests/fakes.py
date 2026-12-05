"""Test doubles shared by several test modules."""

import hashlib
import io
import math

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.embeddings import EMBEDDING_DIM
from app.llm import LLMError

CV = "Python backend developer. FastAPI, SQLAlchemy, PostgreSQL, Docker, pytest, JWT auth. " * 2
JOB = "We need a backend developer with FastAPI, PostgreSQL and Kubernetes experience. " * 2

VALID_ANSWER = {
    "score": 72,
    "summary": "Strong FastAPI and PostgreSQL match; no Kubernetes experience.",
    "matched_skills": ["FastAPI", "PostgreSQL", "Docker"],
    "missing_skills": ["Kubernetes"],
    "suggestions": ["Mention the Docker Compose setup in the CV."],
}


class FakeLLM:
    def __init__(self, *answers: str | LLMError) -> None:
        self.model = "fake-model"
        self.answers = list(answers)
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        if not self.answers:
            raise LLMError("no more answers")
        answer = self.answers.pop(0)
        if isinstance(answer, LLMError):
            raise answer
        return answer

    def close(self) -> None:
        self.closed = True


class FakeEmbedder:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(text) for text in texts]

    @staticmethod
    def _vector(text: str) -> list[float]:
        vec = [0.0] * EMBEDDING_DIM
        for word in text.lower().split():
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % EMBEDDING_DIM] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


def make_pdf(text: str = "") -> bytes:
    """Build a one-page PDF; empty text gives a blank page."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    if text:
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})}
        )
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        lines = [
            f"BT /F1 11 Tf 40 {750 - 14 * i} Td ({line}) Tj ET"
            for i, line in enumerate(escaped.split("\n"))
        ]
        stream = DecodedStreamObject()
        stream.set_data("\n".join(lines).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()
