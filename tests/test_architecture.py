"""Keeps the layers apart: routers speak HTTP, services hold the rules."""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "app"


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
            modules.update(f"{node.module}.{alias.name}" for alias in node.names)
    return modules


def offenders(paths: list[Path], forbidden: tuple[str, ...]) -> list[str]:
    return [
        f"{path.name}: {module}"
        for path in paths
        for module in sorted(imported_modules(path))
        if any(module == name or module.startswith(f"{name}.") for name in forbidden)
    ]


def test_services_do_not_know_about_http() -> None:
    services = list((APP / "services").glob("*.py"))
    assert services
    assert offenders(services, ("fastapi", "starlette", "app.routers", "app.deps")) == []


# health.py only runs SELECT 1, so it talks to the database directly.
def test_routers_leave_queries_and_jobs_to_services() -> None:
    routers = [p for p in (APP / "routers").glob("*.py") if p.name != "health.py"]
    assert offenders(routers, ("sqlalchemy", "kombu", "app.tasks", "app.cache", "app.llm")) == []


@pytest.mark.parametrize("name", ["tasks.py", "ranking.py", "matching.py", "chunking.py"])
def test_core_modules_do_not_import_upwards(name: str) -> None:
    assert offenders([APP / name], ("fastapi", "app.routers", "app.services")) == []
