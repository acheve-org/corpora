"""The HTTP surface (paths, methods, schemas, route order) is pinned, so moving routes between modules is a pure move.

After an intended API change, regenerate the snapshot:  UPDATE_API_SNAPSHOT=1 uv run pytest tests/test_api_surface.py
"""
import json
import os
from pathlib import Path

from fastapi.routing import APIRoute

from corpora.main import app

SNAPSHOT = Path(__file__).parent / "fixtures" / "api_surface.json"


def _surface() -> dict:
    # the order matters: Starlette answers with the first route that matches (/api/terms/export before /api/terms/{id})
    routes = [f"{m} {r.path}" for r in app.routes if isinstance(r, APIRoute) for m in sorted(r.methods)]
    return {"routes": routes, "openapi": app.openapi()}


def test_api_surface_is_unchanged():
    surface = json.loads(json.dumps(_surface()))
    if os.environ.get("UPDATE_API_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(surface, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert surface["routes"] == expected["routes"], "route order or set changed"
    assert surface["openapi"] == expected["openapi"], "OpenAPI document changed"
