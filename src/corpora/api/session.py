"""Sign-in, sign-out and the health check."""
import asyncio
import logging
import os

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import (
    auth,
)

router = APIRouter()


def _client_address(request) -> str:
    """The address failed logins are counted against (the first X-Forwarded-For hop only if CORPORA_TRUST_PROXY=1)."""
    if os.environ.get("CORPORA_TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


def _secure(request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "") if os.environ.get("CORPORA_TRUST_PROXY") == "1" else ""
    return request.url.scheme == "https" or proto == "https"


@router.get("/api/auth/status")
def auth_status(request: Request):
    """Whether a password is required and whether this request is signed in (public)."""
    return {"required": auth.enabled(), "authenticated": auth.authenticated(request.headers, request.cookies)}


@router.get("/login", include_in_schema=False)
def login_form(request: Request, next: str = "/"):
    target = auth.safe_next(next)
    if not auth.enabled() or auth.authenticated(request.headers, request.cookies):
        return RedirectResponse(target, status_code=303)
    return HTMLResponse(auth.login_page(auth.language(request.headers.get("accept-language", "")), target))


@router.post("/login", include_in_schema=False)
async def login(request: Request, password: str = Form(""), next: str = Form("/")):
    target = auth.safe_next(next)
    lang = auth.language(request.headers.get("accept-language", ""))
    if not auth.enabled():
        return RedirectResponse(target, status_code=303)
    who = _client_address(request)
    wait = auth.retry_after(who)
    if wait:
        return HTMLResponse(auth.login_page(lang, target, "limited", wait), status_code=429,
                            headers={"Retry-After": str(wait)})
    if not auth.check_password(password):
        auth.record_failure(who)
        logging.getLogger("corpora.auth").warning("Failed login from %s", who)
        await asyncio.sleep(0.5)                       # slows a guessing script a little more
        return HTMLResponse(auth.login_page(lang, target, "wrong"), status_code=401)
    auth.clear_failures(who)
    value, life = auth.make_cookie()
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(auth.COOKIE, value, max_age=life, httponly=True, samesite="strict", secure=_secure(request))
    return response


@router.post("/logout", include_in_schema=False)
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(auth.COOKIE)
    return response


@router.get("/healthz", include_in_schema=False)
def healthz():
    """For a reverse proxy or container health check; answers without a login and reveals nothing."""
    return {"ok": True}
