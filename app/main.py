"""FastAPI application entry point."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.types import Scope

from app.config import settings
from app.errors import ServiceError
from app.routers import applications, auth, health, me, pages

BASE_DIR = Path(__file__).resolve().parent


class CachedStaticFiles(StaticFiles):
    """Fonts never change, so browsers keep them; CSS and JS are revalidated after a deploy."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        is_font = path.endswith(".woff2")
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if is_font else "no-cache"
        )
        return response


app = FastAPI(
    title="Linefit",
    version="0.1.0",
    description=(
        "Compares job postings with a CV, line by line. Create an account or a demo session "
        "under **auth**, then send its token as a Bearer token."
    ),
    responses={400: {"description": "The request body could not be read"}},
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


@app.middleware("http")
async def redirect_moved_site(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """Keep links to the old address working; /health stays for the old host's checks."""
    path = request.url.path
    if settings.moved_to is None or path == "/health":
        return await call_next(request)
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(settings.moved_to.rstrip("/") + path + query, status_code=308)


@app.exception_handler(ServiceError)
def service_error(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default repeats the rejected input: that would echo passwords, and broken
    # Unicode in it cannot be encoded, which turned a bad request into a 500.
    errors = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
    """A visitor who follows a broken link gets a page, API clients keep getting JSON."""
    if exc.status_code == 404 and "text/html" in request.headers.get("accept", ""):
        return pages.not_found(request)
    return await http_exception_handler(request, exc)


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(applications.router)
app.include_router(me.router)
app.include_router(pages.router)
app.mount("/static", CachedStaticFiles(directory=BASE_DIR / "static"), name="static")
