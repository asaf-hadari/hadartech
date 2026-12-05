"""One-time connection of a personal (free) Google account for Drive and Gmail.

    python -m meeting_scribe.google_connect [--port 8765] [--out secrets/google-user-token.json]

Uses the app's OAuth client (GOOGLE_OAUTH_CLIENT_ID/SECRET). Add http://localhost:8765/ to the
client's authorized redirect URIs. Open the printed link, sign in with the account whose Drive
and mailbox the app should use, and approve. The browser returns to localhost and the refresh
token is saved. On a server without a browser, open the link on any computer; when the browser
fails to load the localhost page, paste the address it shows here.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from .auth import AUTH_URL, TOKEN_URL
from .config import get_settings
from .google_auth import USER_SCOPES


def auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    return f"{AUTH_URL}?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(USER_SCOPES), "state": state,
        "access_type": "offline", "prompt": "consent",  # always return a refresh token
    })


def exchange(code: str, client_id: str, client_secret: str, redirect_uri: str,
             http: httpx.Client | None = None) -> dict:
    http = http or httpx.Client(timeout=30)
    r = http.post(TOKEN_URL, data={"code": code, "client_id": client_id, "client_secret": client_secret,
                                   "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
    r.raise_for_status()
    tok = r.json()
    if "refresh_token" not in tok:
        raise SystemExit("Google did not return a refresh token – remove the app's access at "
                         "myaccount.google.com/permissions and try again")
    granted = set(tok.get("scope", "").split())
    missing = [s for s in USER_SCOPES if s not in granted]
    if missing:
        raise SystemExit(f"Not all permissions were approved (missing: {', '.join(missing)}) – try again "
                         "and tick every checkbox")
    return {"type": "authorized_user", "client_id": client_id, "client_secret": client_secret,
            "refresh_token": tok["refresh_token"]}


def save(info: dict, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(info, f)


def _code_from(query: str, state: str) -> str:
    q = parse_qs(query)
    if q.get("error"):
        raise SystemExit(f"Consent cancelled: {q['error'][0]}")
    if q.get("state", [""])[0] != state:
        raise SystemExit("State mismatch – start again")
    return q["code"][0]


def main(argv: list[str] | None = None) -> None:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--out", default=s.google_user_token_file or "secrets/google-user-token.json")
    a = ap.parse_args(argv)
    if not (s.google_oauth_client_id and s.google_oauth_client_secret):
        raise SystemExit("Set GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET in .env first")

    redirect_uri = f"http://localhost:{a.port}/"
    state = secrets.token_urlsafe(24)
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            result["query"] = urlparse(self.path).query
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h2 dir=rtl>החיבור התקבל – אפשר לסגור את החלון.</h2>".encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", a.port), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    print("Open this link, sign in with the Google account to use, and approve:\n")
    print(auth_url(s.google_oauth_client_id, redirect_uri, state), "\n")
    print("Waiting… (or paste here the localhost address the browser ended on, then Enter)")

    pasted: dict[str, str] = {}
    threading.Thread(target=lambda: pasted.setdefault("url", input()), daemon=True).start()
    while "query" not in result and "url" not in pasted:
        time.sleep(0.3)
    query = result.get("query") or urlparse(pasted["url"].strip()).query
    server.server_close()

    code = _code_from(query, state)
    save(exchange(code, s.google_oauth_client_id, s.google_oauth_client_secret, redirect_uri), a.out)
    print(f"Saved {a.out}. Set GOOGLE_USER_TOKEN_FILE={a.out} in .env (in Docker: /secrets/…).")


if __name__ == "__main__":
    main()
