"""Google OAuth for a YouTube channel: the authorization-code flow with PKCE, and its tokens.

The existing Google OAuth Web client (its id and secret are in the keychain as
`youtube_client_id` / `youtube_client_secret`) asks for offline access with consent every
time, so Google always returns a refresh token. That refresh token is the only thing kept
(in the keychain, `youtube_refresh_token_<brand>`); an access token lives in memory only.

`PendingStates` holds each sign-in's `state` and PKCE verifier server-side: random, bound to
one brand, single use, gone after 10 minutes. The state is the callback's CSRF protection.

`invalid_grant` from the token endpoint is its own error, `RevokedGrant`: the owner revoked
access, or the refresh token expired after 7 days because the Google app is in Testing.
Nothing here ever logs or returns a token.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from aos.adapters.social.transport import GraphError, https_request, send
from aos.common.logging_setup import register_secret
from aos.ports.media import MediaError

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - an endpoint, not a secret
TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
READONLY = "https://www.googleapis.com/auth/youtube.readonly"
UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPES = (READONLY, UPLOAD)
CALLBACK_PATH = "/api/oauth/youtube/callback"
START_PATH = "/api/oauth/youtube/start"
CLIENT_ID_KEY = "youtube_client_id"
CLIENT_SECRET_KEY = "youtube_client_secret"  # noqa: S105 - a keychain name, not a secret
STATE_TTL_SECONDS = 600.0
RECONNECT = "Reconnect it: Settings → the workspace → Social accounts → Reconnect YouTube."
TIMEOUT_SECONDS = 30


def refresh_key(brand: str) -> str:
    """The keychain name of a brand's refresh token (team_wiring reads the same name)."""
    return f"youtube_refresh_token_{brand}"


def redirect_uri(host: str, port: int) -> str:
    """The callback Google sends the browser back to, exactly as registered on the client."""
    name = f"[{host}]" if ":" in host else host
    return f"http://{name}:{port}{CALLBACK_PATH}"


class RevokedGrant(MediaError):
    """Google answered invalid_grant: the refresh token is revoked or expired."""


@dataclass(frozen=True, slots=True)
class Pending:
    brand: str
    verifier: str
    created: float


class PendingStates:
    """Sign-ins under way: state -> (brand, PKCE verifier), single use, 10 minutes."""

    def __init__(self, ttl: float = STATE_TTL_SECONDS, clock: object = time.monotonic) -> None:
        self._ttl = ttl
        self._clock = clock
        self._held: dict[str, Pending] = {}
        self._lock = threading.Lock()

    def begin(self, brand: str) -> tuple[str, str]:
        """A fresh (state, verifier) bound to this brand."""
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)  # 86 characters, inside PKCE's 43-128
        with self._lock:
            self._sweep()
            self._held[state] = Pending(brand, verifier, self._now())
        return state, verifier

    def take(self, state: str) -> Pending | None:
        """The sign-in this state began, once; None when unknown, used or expired."""
        with self._lock:
            self._sweep()
            return self._held.pop(state, None) if state else None

    def _sweep(self) -> None:
        cutoff = self._now() - self._ttl
        for key in [k for k, p in self._held.items() if p.created < cutoff]:
            del self._held[key]

    def _now(self) -> float:
        return float(self._clock())  # type: ignore[operator]


def challenge(verifier: str) -> str:
    """PKCE S256: base64url(sha256(verifier)) without padding."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def authorize_url(client_id: str, redirect: str, state: str, verifier: str) -> str:
    query = {
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": challenge(verifier),
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urllib.parse.urlencode(query)}"


@dataclass(frozen=True, slots=True)
class Grant:
    access_token: str
    expires_in: float
    refresh_token: str = ""
    scopes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChannelInfo:
    id: str
    title: str
    subscribers: str = ""
    videos: str = ""


@dataclass(frozen=True)
class GoogleOAuth:
    """The client's token calls, and the two reads the connection needs."""

    client_id: str
    client_secret: str

    def exchange(self, code: str, verifier: str, redirect: str) -> Grant:
        return self._token(
            {
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": redirect,
                "grant_type": "authorization_code",
            }
        )

    def refresh(self, refresh_token: str) -> Grant:
        return self._token({"refresh_token": refresh_token, "grant_type": "refresh_token"})

    def _token(self, fields: dict[str, str]) -> Grant:
        form = {"client_id": self.client_id, "client_secret": self.client_secret, **fields}
        data = token_call(urllib.parse.urlencode(form).encode("utf-8"))
        access = data.get("access_token")
        if not isinstance(access, str) or not access:
            msg = "Google did not return an access token"
            raise MediaError(msg)
        register_secret(access)
        refresh = data.get("refresh_token")
        refresh = refresh if isinstance(refresh, str) else ""
        register_secret(refresh)
        lifetime = data.get("expires_in", 3600)
        scope = data.get("scope")
        return Grant(
            access,
            float(lifetime) if isinstance(lifetime, int | float) else 3600.0,
            refresh,
            tuple(str(scope).split()) if isinstance(scope, str) else (),
        )


def token_call(form: bytes) -> dict[str, object]:
    """POST the token endpoint; invalid_grant becomes RevokedGrant. The form is never logged."""
    request = https_request(
        TOKEN_URL,
        data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(  # noqa: S310 - https_request enforced https
            request, timeout=TIMEOUT_SECONDS
        ) as response:
            body = response.read()
    except urllib.error.HTTPError as failure:
        error, description = _oauth_error(failure.read())
        if error == "invalid_grant":
            msg = f"Google refused the stored YouTube token (invalid_grant). {RECONNECT}"
            raise RevokedGrant(msg) from failure
        msg = f"Google token call failed: HTTP {failure.code} {error} {description}".strip()
        raise GraphError(msg, status=failure.code) from failure
    except (urllib.error.URLError, TimeoutError, OSError) as failure:
        msg = f"could not reach Google: {getattr(failure, 'reason', failure)}"
        raise GraphError(msg, network=True) from failure
    try:
        data = json.loads(body)
    except ValueError as bad:
        msg = "Google answered the token call with something that is not JSON"
        raise MediaError(msg) from bad
    return data if isinstance(data, dict) else {}


def _oauth_error(body: bytes) -> tuple[str, str]:
    try:
        data = json.loads(body)
    except ValueError:
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    error = data.get("error")
    if isinstance(error, dict):  # a Google API error body, not an OAuth one
        return str(error.get("status", "")), str(error.get("message", ""))[:200]
    return str(error or ""), str(data.get("error_description", ""))[:200]


def my_channel(access_token: str) -> ChannelInfo | None:
    """channels.list?part=snippet,statistics&mine=true: the signed-in channel, or None."""
    query = urllib.parse.urlencode({"part": "snippet,statistics", "mine": "true"})
    headers = {"Authorization": f"Bearer {access_token}"}
    items = send(https_request(f"{CHANNELS_URL}?{query}", headers=headers)).json().get("items")
    first = items[0] if isinstance(items, list) and items else None
    if not isinstance(first, dict):
        return None
    snippet = first.get("snippet") if isinstance(first.get("snippet"), dict) else {}
    stats = first.get("statistics") if isinstance(first.get("statistics"), dict) else {}
    return ChannelInfo(
        id=str(first.get("id", "")),
        title=str(snippet.get("title", "")),  # type: ignore[union-attr]
        subscribers=str(stats.get("subscriberCount", "")),  # type: ignore[union-attr]
        videos=str(stats.get("videoCount", "")),  # type: ignore[union-attr]
    )


def granted_scopes(access_token: str) -> tuple[str, ...]:
    """The scopes an access token carries, from Google's tokeninfo."""
    query = urllib.parse.urlencode({"access_token": access_token})
    scope = send(https_request(f"{TOKENINFO_URL}?{query}")).json().get("scope")
    return tuple(str(scope).split()) if isinstance(scope, str) else ()


def missing_scopes(scopes: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(s for s in SCOPES if s not in scopes)


@dataclass(frozen=True, slots=True)
class ChannelCheck:
    """The daily check of one connection. Never holds a token."""

    ok: bool
    channel: ChannelInfo | None = None
    scopes: tuple[str, ...] = ()
    revoked: bool = False
    problem: str = ""


def check_connection(oauth: GoogleOAuth, refresh_token: str) -> ChannelCheck:
    """Refresh works, the channel is readable and both scopes are there. GETs only."""
    try:
        grant = oauth.refresh(refresh_token)
    except RevokedGrant as revoked:
        return ChannelCheck(False, revoked=True, problem=str(revoked))
    except MediaError as failure:
        return ChannelCheck(False, problem=f"token refresh failed: {failure}")
    try:
        scopes = granted_scopes(grant.access_token)
        channel = my_channel(grant.access_token)
    except MediaError as failure:
        return ChannelCheck(False, problem=f"channel read failed: {failure}")
    missing = missing_scopes(scopes)
    if channel is None:
        return ChannelCheck(False, None, scopes, problem="no YouTube channel on this account")
    if missing:
        named = ", ".join(s.rsplit("/", 1)[-1] for s in missing)
        return ChannelCheck(False, channel, scopes, problem=f"missing scope: {named}. {RECONNECT}")
    return ChannelCheck(True, channel, scopes)
