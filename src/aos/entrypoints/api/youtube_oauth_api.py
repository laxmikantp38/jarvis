"""Connecting a brand's YouTube channel with Google's sign-in, from this machine only.

- `GET /api/oauth/youtube/start?brand=ghumr` (this interface only) sends the browser to Google
  with a fresh single-use state and a PKCE challenge;
- `POST /api/oauth/youtube/begin` does the same but answers the Google URL, for the desktop
  window, which opens it in the system browser;
- `GET /api/oauth/youtube/callback` is where Google sends the browser back. It is a top-level
  navigation from Google, so the same-origin check cannot apply: it answers loopback only, and
  the state (bound to the brand, 10 minutes, used once) is the CSRF protection. It swaps the
  code for tokens, reads the channel, keeps the refresh token in the keychain, records the
  channel (no secrets), turns the brand's `youtube` flag on and reloads the publishers;
- `GET /api/oauth/youtube/status?brand=` and `POST /api/oauth/youtube/disconnect` for Settings.

Every answer to the browser is a small HTML page that never carries a secret.
"""

from __future__ import annotations

import html
import logging
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from aos.adapters.social import youtube_oauth
from aos.adapters.social.youtube_oauth import (
    CALLBACK_PATH,
    CLIENT_ID_KEY,
    CLIENT_SECRET_KEY,
    START_PATH,
    GoogleOAuth,
    Pending,
    PendingStates,
    authorize_url,
    missing_scopes,
    redirect_uri,
    refresh_key,
)
from aos.adapters.system.brand_config import set_youtube
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.app.marketing.destinations import sync_connected
from aos.app.marketing.youtube_health import YouTubeHealth
from aos.common import paths
from aos.entrypoints.api.guard import LOOPBACK, json_body, local_host, local_only, text
from aos.entrypoints.service.keychain import secret
from aos.entrypoints.service.team_wiring import refresh
from aos.entrypoints.service.youtube_wiring import youtube_health
from aos.ports.media import MediaError

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)
NO_STORE = {"Cache-Control": "no-store"}
LOOPBACK_CLIENTS = {"127.0.0.1", "::1", "localhost"}
BAD_STATE = (
    "This sign-in link has expired or was already used. "
    "Start again from Settings → Social accounts → Connect YouTube."
)


def register_youtube_oauth_api(app: FastAPI, runtime: Runtime) -> None:
    states = PendingStates()
    guard = [Depends(local_only(runtime))]
    reads = [Depends(local_host(runtime))]

    def redirect() -> str:
        return redirect_uri(runtime.settings.server.host, runtime.settings.server.port)

    def begin(brand: str) -> str:
        """The Google URL for a new sign-in; ValueError says why there is none."""
        if runtime.settings.marketing.brand(brand) is None:
            msg = f"{brand or 'that'} is not a configured brand"
            raise ValueError(msg)
        client = _secret(runtime, CLIENT_ID_KEY)
        if not client or not _secret(runtime, CLIENT_SECRET_KEY):
            msg = "the Google OAuth client id or secret is not in the keychain"
            raise ValueError(msg)
        state, verifier = states.begin(brand)
        return authorize_url(client, redirect(), state, verifier)

    @app.get(START_PATH, dependencies=guard)
    def start(brand: str = "") -> Any:
        try:
            return RedirectResponse(begin(brand.strip().lower()), status_code=302, headers=NO_STORE)
        except ValueError as why:
            return page(f"YouTube was not connected: {why}.", 400)

    @app.post("/api/oauth/youtube/begin", dependencies=guard)
    async def begin_json(http: HttpRequest) -> JSONResponse:
        brand = text(await json_body(http), "brand").strip().lower()
        try:
            url = await run_in_threadpool(begin, brand)
        except ValueError as why:
            return JSONResponse({"ok": False, "message": str(why)}, 400, headers=NO_STORE)
        return JSONResponse({"ok": True, "url": url}, headers=NO_STORE)

    @app.get(CALLBACK_PATH)
    async def callback(
        http: HttpRequest, state: str = "", code: str = "", error: str = ""
    ) -> HTMLResponse:
        if not _from_loopback(http, runtime.settings.server.port):
            return page("Refused: the YouTube sign-in can only finish on this computer.", 403)
        pending = states.take(state)
        if pending is None:
            return page(BAD_STATE, 400)
        if error or not code:
            return page(f"YouTube was not connected: Google said {error or 'no code'}.", 400)
        ok, message = await run_in_threadpool(connect, runtime, code, pending, redirect())
        return page(message, 200 if ok else 502)

    @app.get("/api/oauth/youtube/status", dependencies=reads)
    def status(brand: str = "") -> JSONResponse:
        key = brand.strip().lower()
        entry = health_of(runtime).get(key) or {}
        return JSONResponse(
            {
                "brand": key,
                "configured": runtime.settings.marketing.brand(key) is not None,
                "has_token": bool(_secret(runtime, refresh_key(key))) if key else False,
                "channel_id": entry.get("channel_id", ""),
                "channel_title": entry.get("channel_title", ""),
                "healthy": entry.get("healthy"),
                "problem": entry.get("problem", ""),
                "checked_at": entry.get("checked_at"),
                "connected_at": entry.get("connected_at"),
                "start_url": f"{START_PATH}?brand={key}",
            },
            headers=NO_STORE,
        )

    @app.post("/api/oauth/youtube/disconnect", dependencies=guard)
    async def disconnect(http: HttpRequest) -> JSONResponse:
        brand = text(await json_body(http), "brand").strip().lower()
        if runtime.settings.marketing.brand(brand) is None:
            return JSONResponse({"ok": False, "message": "Not a configured brand."}, 400)

        def work() -> str:
            _store(runtime).delete(refresh_key(brand))
            health_of(runtime).disconnected(brand)
            _reload(runtime)
            return "YouTube disconnected: the refresh token is deleted."

        said = await run_in_threadpool(work)
        return JSONResponse({"ok": True, "message": said}, headers=NO_STORE)


def connect(runtime: Runtime, code: str, pending: Pending, redirect: str) -> tuple[bool, str]:
    """Swap the code, read the channel, then keep the token: in that order, so a half-done
    sign-in never leaves a token behind. Never says a secret."""
    brand = pending.brand
    oauth = GoogleOAuth(_secret(runtime, CLIENT_ID_KEY), _secret(runtime, CLIENT_SECRET_KEY))
    try:
        grant = oauth.exchange(code, pending.verifier, redirect)
        missing = missing_scopes(grant.scopes) if grant.scopes else ()
        channel = youtube_oauth.my_channel(grant.access_token)
    except MediaError as failure:
        log.warning("YouTube sign-in for %s failed: %s", brand, failure)
        return False, f"YouTube was not connected: {failure}"
    if not grant.refresh_token:
        return False, "YouTube was not connected: Google sent no refresh token. Try again."
    if missing:
        named = ", ".join(s.rsplit("/", 1)[-1] for s in missing)
        return False, f"YouTube was not connected: permission not granted for {named}."
    if channel is None or not channel.id:
        return False, "YouTube was not connected: this Google account has no YouTube channel."
    _store(runtime).set(refresh_key(brand), grant.refresh_token)
    health_of(runtime).connected(brand, channel.id, channel.title, grant.scopes)
    enable(runtime, brand)
    _reload(runtime)
    log.info("YouTube connected for %s: channel %s", brand, channel.id)
    return True, f"YouTube connected: {channel.title} ({channel.id}). You can close this tab."


def enable(runtime: Runtime, brand: str) -> None:
    """The brand's youtube flag on: in the running settings, and in config.toml for restarts."""
    found = runtime.settings.marketing.brand(brand)
    if found is not None:
        found.youtube = True
    config = getattr(runtime, "config_file", None) or paths.config_file()
    try:
        set_youtube(config, brand, on=True)
    except OSError:
        log.warning("could not turn youtube on in config.toml for %s", brand, exc_info=True)


def health_of(runtime: Runtime) -> YouTubeHealth:
    watch = getattr(getattr(runtime, "social_health", None), "youtube", None)
    if isinstance(watch, YouTubeHealth):
        return watch
    return youtube_health(runtime.settings, lambda _text: None)


def _reload(runtime: Runtime) -> None:
    studio = getattr(runtime, "studio", None)
    if studio is None:
        return
    try:
        refresh(studio, runtime.settings)
        accounts = getattr(runtime, "social_accounts", None)
        if accounts is not None:
            sync_connected(accounts, runtime.projects, studio.publishers)
    except Exception:  # the token is stored; a restart picks it up
        log.warning("reloading the publishers after a YouTube change failed", exc_info=True)


def _store(runtime: Runtime) -> Any:
    return getattr(runtime, "secrets", None) or KeyringSecretStore()


def _secret(runtime: Runtime, name: str) -> str:
    store = getattr(runtime, "secrets", None)
    return (store.get(name) or "") if store is not None else secret(name)


def _from_loopback(http: HttpRequest, port: int) -> bool:
    client = http.client.host if http.client else ""
    host = (http.headers.get("host") or "").lower()
    return client in LOOPBACK_CLIENTS and host in {f"{name}:{port}" for name in LOOPBACK}


def page(message: str, status: int) -> HTMLResponse:
    body = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>YouTube</title>"
        "<style>body{font-family:system-ui,sans-serif;background:#050e1c;color:#cfe8ff;"
        "display:grid;place-items:center;height:100vh;margin:0}p{max-width:36rem;"
        "line-height:1.5;padding:0 1rem}</style></head>"
        f"<body><p>{html.escape(message)}</p></body></html>"
    )
    return HTMLResponse(body, status_code=status, headers=NO_STORE)
