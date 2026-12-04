"""TECHSPEC.md §1 / RULES.md §3.1: nothing in app/domain/ imports a framework, database, HTTP client, YAML,
LLM SDK, adapter, API or agent module. The build fails if it does."""
from __future__ import annotations

import ast
from pathlib import Path

DOMAIN = Path(__file__).resolve().parents[1] / "app" / "domain"
FORBIDDEN = ("fastapi", "sqlite3", "httpx", "yaml", "groq", "app.adapters", "app.api", "app.agent")


def _imports(path: Path) -> list[str]:
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module or "")
    return names


def test_domain_imports_nothing_forbidden():
    files = list(DOMAIN.rglob("*.py"))
    assert files, "app/domain/ has no Python files"
    bad = [(f.relative_to(DOMAIN.parent).as_posix(), n) for f in files for n in _imports(f)
           if any(n == x or n.startswith(x + ".") for x in FORBIDDEN)]
    assert bad == [], f"forbidden imports in the domain: {bad}"
