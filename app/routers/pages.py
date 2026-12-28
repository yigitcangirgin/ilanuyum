"""HTML pages (Jinja2). The pages talk to the JSON API with fetch()."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import settings

BASE_DIR = Path(__file__).resolve().parent.parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")

router = APIRouter()


# The token lives in localStorage, so only our own scripts may run on these pages.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        "img-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; "
        "frame-ancestors 'none'"
    ),
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Content-Type-Options": "nosniff",
}


def _deployment() -> dict[str, bool]:
    """What the pages say about data and jobs depends on how this instance is set up."""
    return {
        "hosted_embeddings": settings.embedding_provider == "gemini",
        "has_worker": not settings.task_always_eager,
    }


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {"page": "index", "demo_enabled": settings.demo_enabled, **_deployment()},
        headers=SECURITY_HEADERS,
    )


@router.get("/app", response_class=HTMLResponse, include_in_schema=False)
def dashboard(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {"page": "dashboard", **_deployment()},
        headers=SECURITY_HEADERS,
    )


def not_found(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "404.html", {"page": "missing"}, status_code=404, headers=SECURITY_HEADERS
    )
