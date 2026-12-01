"""Test doubles shared by several test modules."""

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
