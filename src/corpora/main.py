"""FastAPI application: JSON API + static single-page UI."""
import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import auth, db, logsetup, trash
from .api import analysis as analysis_api
from .api import backup as backup_api
from .api import corpora as corpora_api
from .api import documents as documents_api
from .api import imports as imports_api
from .api import jobs as jobs_api
from .api import languages as languages_api
from .api import parallel as parallel_api
from .api import projects as projects_api
from .api import session as session_api
from .api import terms as terms_api
from .api import translations as translations_api
from .api import trash as trash_api


@asynccontextmanager
async def lifespan(_app):
    logsetup.configure()
    db.init_db()
    with db.session() as conn:
        trash.purge_expired(conn)
    yield


app = FastAPI(title="Corpora", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request, call_next):
    """One warning line for every request slower than CORPORA_SLOW_MS or ending in a server error."""
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logging.getLogger("corpora.http").exception("%s %s failed", request.method, request.url.path)
        raise
    ms = (time.perf_counter() - t0) * 1000
    if response.status_code >= 500:
        logging.getLogger("corpora.http").error("%s %s -> %s (%.0f ms)", request.method, request.url.path,
                                                response.status_code, ms)
    elif logsetup.slow_ms() and ms >= logsetup.slow_ms():
        logging.getLogger("corpora.http").warning("Slow: %s %s took %.0f ms", request.method, request.url.path, ms)
    return response


@app.middleware("http")
async def require_login(request, call_next):
    """With CORPORA_PASSWORD set, nothing but the login page answers without a session (see auth.py)."""
    path = request.url.path
    if auth.enabled() and path not in auth.PUBLIC and not auth.authenticated(request.headers, request.cookies):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Authentication required"}, status_code=401,
                                headers={"WWW-Authenticate": "Bearer"})
        return RedirectResponse(auth.login_redirect(path, request.url.query), status_code=303)
    return await call_next(request)


# CORPORA_STATIC_DIR serves a UI build from elsewhere (end-to-end tests); the default is the packaged one.
STATIC = os.environ.get("CORPORA_STATIC_DIR") or os.path.join(os.path.dirname(__file__), "static")


_UI_MISSING = (
    "<!doctype html><meta charset=utf-8><title>Corpora</title>"
    "<h1>UI not built</h1><p>Run <code>mise run ui:build</code> and reload.</p>"
)


class _StaticApp:
    """Serves the built UI, or a 503 page when it is missing. Other methods than GET/HEAD get a 405 either way, so a
    write to a removed API route (or the GET-only path of one) says so instead of reporting a missing UI.

    STATIC is looked up per request so the check follows the directory's current state.
    """

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD"):
            await Response("Method Not Allowed", status_code=405, headers={"Allow": "GET, HEAD"})(scope, receive, send)
            return
        if scope["type"] == "http" and not os.path.isfile(os.path.join(STATIC, "index.html")):
            await HTMLResponse(_UI_MISSING, status_code=503)(scope, receive, send)
            return
        await StaticFiles(directory=STATIC, html=True)(scope, receive, send)


def _static_app() -> _StaticApp:
    return _StaticApp()


# The routers answer before the static UI, which takes whatever is left.
for _router in (session_api, projects_api, translations_api, languages_api, corpora_api, imports_api, parallel_api,
                jobs_api, documents_api, analysis_api, terms_api, trash_api, backup_api):
    app.include_router(_router.router)
app.mount("/", _static_app(), name="static")
