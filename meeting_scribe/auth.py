"""Sign in with the organization's Google accounts (OpenID Connect).

Enabled when GOOGLE_OAUTH_CLIENT_ID is set. Only accounts of ALLOWED_EMAIL_DOMAINS (Workspace
domain) may sign in. The signed-in user is the requester: no typing of e-mail addresses, and
each user sees only their own orders.
"""
from __future__ import annotations

import secrets
from typing import Callable
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from .config import Settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


def google_id_token_verifier(client_id: str) -> Callable[[str], dict]:
    def verify(token: str) -> dict:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2 import id_token
        return id_token.verify_oauth2_token(token, GoogleRequest(), client_id)
    return verify


def auth_enabled(s: Settings) -> bool:
    return bool(s.google_oauth_client_id)


def current_user(request: Request, s: Settings) -> dict | None:
    """The signed-in user, None when login is disabled; 401 when enabled and not signed in."""
    if not auth_enabled(s):
        return None
    user = request.session.get("user")
    if not user:
        raise HTTPException(401, "יש להתחבר עם חשבון Google של הארגון")
    return user


def make_router(s: Settings, http: httpx.Client | None = None,
                verify_id_token: Callable[[str], dict] | None = None) -> APIRouter:
    router = APIRouter()
    http = http or httpx.Client(timeout=30)
    verify = verify_id_token or google_id_token_verifier(s.google_oauth_client_id)
    redirect_uri = f"{s.public_base_url.rstrip('/')}/auth/callback"

    @router.get("/auth/login")
    def login(request: Request):
        state = secrets.token_urlsafe(24)
        request.session["oauth_state"] = state
        params = {"client_id": s.google_oauth_client_id, "redirect_uri": redirect_uri, "response_type": "code",
                  "scope": "openid email profile", "state": state, "prompt": "select_account"}
        if len(s.allowed_domains) == 1:
            params["hd"] = s.allowed_domains[0]  # Google shows only accounts of this domain
        return RedirectResponse(f"{AUTH_URL}?{urlencode(params)}")

    @router.get("/auth/callback")
    def callback(request: Request, code: str = "", state: str = "", error: str = ""):
        if error:
            raise HTTPException(403, f"ההתחברות בוטלה ({error})")
        if not state or state != request.session.pop("oauth_state", None):
            raise HTTPException(400, "בקשת התחברות לא תקינה – נסו שוב")
        r = http.post(TOKEN_URL, data={"code": code, "client_id": s.google_oauth_client_id,
                                       "client_secret": s.google_oauth_client_secret,
                                       "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
        if r.status_code >= 400:
            raise HTTPException(502, "Google לא אישר את ההתחברות")
        claims = verify(r.json()["id_token"])  # signature, audience, expiry
        email = (claims.get("email") or "").lower()
        domain = email.rpartition("@")[2]
        if not claims.get("email_verified") or (s.allowed_domains and domain not in s.allowed_domains):
            raise HTTPException(403, "רק חשבונות Google של הארגון מורשים")
        if s.allowed_domains and claims.get("hd") not in s.allowed_domains:
            raise HTTPException(403, "רק חשבונות Google Workspace של הארגון מורשים")
        request.session["user"] = {"email": email, "name": claims.get("name", "")}
        return RedirectResponse("/", status_code=303)

    @router.get("/auth/logout")
    def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/", status_code=303)

    return router
