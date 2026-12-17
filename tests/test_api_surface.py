"""The HTTP surface (paths, methods, schemas) is pinned, so moving routes between modules is a pure move.

Which route answers a request can depend on registration order (a static path must precede a `{param}` path that
would also match it); `test_no_route_is_shadowed` checks that, instead of pinning one global order.

After an intended API change, regenerate the snapshot:  UPDATE_API_SNAPSHOT=1 uv run pytest tests/test_api_surface.py
"""
import json
import os
import re
from pathlib import Path

from fastapi.routing import APIRoute

from corpora.main import app

SNAPSHOT = Path(__file__).parent / "fixtures" / "api_surface.json"


def _api_routes(routes=None) -> list[APIRoute]:
    """Every API route in registration order, those of included routers (kept lazily by FastAPI) in place."""
    found = []
    for r in app.routes if routes is None else routes:
        if isinstance(r, APIRoute):
            found.append(r)
        elif hasattr(r, "original_router"):
            found.extend(_api_routes(r.original_router.routes))
    return found


def _surface() -> dict:
    routes = sorted(f"{m} {r.path}" for r in _api_routes() for m in r.methods)
    return {"routes": routes, "openapi": app.openapi()}


def test_api_surface_is_unchanged():
    surface = json.loads(json.dumps(_surface()))
    if os.environ.get("UPDATE_API_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(surface, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert surface["routes"] == expected["routes"], "the set of routes changed"
    assert surface["openapi"] == expected["openapi"], "OpenAPI document changed"


def test_no_route_is_shadowed():
    """Starlette answers with the first route that matches (/api/terms/export must precede /api/terms/{term_id})."""
    routes = _api_routes()
    for j, later in enumerate(routes):
        probe = re.sub(r"\{[^}]+\}", "x", later.path)
        for earlier in routes[:j]:
            if earlier.path != later.path and later.methods & earlier.methods and earlier.path_regex.match(probe):
                raise AssertionError(f"{earlier.path} is registered before {later.path} and would answer for it")
