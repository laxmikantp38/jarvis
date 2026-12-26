"""Read-only Google reporting over plain HTTPS, and a fixture stand-in.

One service-account key (JSON, from the OS keychain at the moment of each call). It is used only
to sign a short-lived JWT (RS256, via the `cryptography` package that is already installed) that
is exchanged for an access token; the token lives in memory only. GA4 and Search Console use
read-only scopes. Merchant Center has no read-only scope, so the `content` scope is used and the
code itself is the guard: on the Merchant host only GETs, and the one POST that is a read
(`reports:search`), can be sent; there is no insert, update or delete call in this file.
Only fixed Google hosts over https. Nothing from the key, the token or a Google answer body is put into an error or a log line.
"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from aos.ports.reporting import (
    GA4_REPORTS,
    MERCHANT_QUERIES,
    MERCHANT_READS,
    SEARCH_REPORTS,
    NotConnected,
    RateLimited,
    Refused,
    ReportingError,
    ServerError,
    Unavailable,
)

TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - an address, not a secret
GA4_URL = "https://analyticsdata.googleapis.com/v1beta/properties/{id}:runReport"
SEARCH_URL = "https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"
MERCHANT_HOST = "merchantapi.googleapis.com"
MERCHANT_BASE = f"https://{MERCHANT_HOST}"
MERCHANT_ACCOUNT_URL = MERCHANT_BASE + "/accounts/v1/accounts/{id}"
MERCHANT_PRODUCTS_URL = MERCHANT_BASE + "/products/v1/accounts/{id}/products"
MERCHANT_SEARCH_URL = MERCHANT_BASE + "/reports/v1/accounts/{id}/reports:search"
HOSTS = frozenset(
    {
        "oauth2.googleapis.com",
        "analyticsdata.googleapis.com",
        "www.googleapis.com",
        MERCHANT_HOST,
    }
)
SCOPE_MERCHANT = "https://www.googleapis.com/auth/content"
MERCHANT_PAGE_SIZE_MAX = 1000
SCOPE_GA4 = "https://www.googleapis.com/auth/analytics.readonly"
SCOPE_SEARCH = "https://www.googleapis.com/auth/webmasters.readonly"
TIMEOUT_SECONDS = 25
GET_TRIES = 3
"""A long product page sometimes dies mid-download (a TLS reset); a GET is simply asked again."""
MAX_BYTES = 4 * 1024 * 1024
Transport = Callable[[urllib.request.Request, float], tuple[int, bytes]]


def _urlopen(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310 - https only
            return int(reply.status), bytes(reply.read(MAX_BYTES + 1))
    except urllib.error.HTTPError as failure:
        return int(failure.code), bytes(failure.read(MAX_BYTES + 1))


def _b64(data: bytes) -> bytes:
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def _status_error(what: str, status: int) -> ReportingError:
    if status in {401, 403}:
        return Refused(
            f"{what} refused access ({status}): check the key, that the API is enabled, and that "
            "the service account is added to the property"
        )
    if status == 429:  # noqa: PLR2004
        return RateLimited(f"{what} is rate limiting this project (429)")
    if status >= 500:  # noqa: PLR2004
        return ServerError(f"{what} had a server error ({status})")
    return Unavailable(f"{what} answered {status}")


class HttpGoogleReporting:
    def __init__(  # noqa: PLR0913,PLR0917 - injectable collaborators, all but two have defaults
        self,
        credential: Callable[[], str],
        ga4_property: str,
        site_url: str,
        merchant_account: str = "",
        transport: Transport = _urlopen,
        clock: Callable[[], float] = time.time,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._credential = credential
        self._property = ga4_property.strip().removeprefix("properties/")
        self._site = site_url.strip()
        self._merchant = merchant_account.strip().removeprefix("accounts/")
        self._transport = transport
        self._clock = clock
        self._timeout = timeout
        self._tokens: dict[str, tuple[str, float]] = {}

    def ga4(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        if name not in GA4_REPORTS:
            raise ReportingError(f"{name!r} is not a GA4 report Kabir may read")
        if not self._property.isdigit():
            raise NotConnected("no GA4 property id is set ([growth] ga4_property_id)")
        url = GA4_URL.format(id=self._property)
        return self._post("Google Analytics", url, SCOPE_GA4, body)

    def search(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        if name not in SEARCH_REPORTS:
            raise ReportingError(f"{name!r} is not a Search Console report Kabir may read")
        if not self._site:
            raise NotConnected("no Search Console site is set ([growth] search_console_site)")
        url = SEARCH_URL.format(site=urllib.parse.quote(self._site, safe=""))
        return self._post("Search Console", url, SCOPE_SEARCH, body)

    def merchant(self, name: str, params: dict[str, str]) -> dict[str, Any]:
        if name not in MERCHANT_READS:
            raise ReportingError(f"{name!r} is not a Merchant Center read Kabir may make")
        account = self._merchant_id()
        template = MERCHANT_ACCOUNT_URL if name == "merchant_account" else MERCHANT_PRODUCTS_URL
        query = {k: v for k, v in params.items() if k in {"pageSize", "pageToken"} and v}
        url = template.format(id=account)
        if query:
            url += "?" + urllib.parse.urlencode(query)
        return self._call("Merchant Center", url, SCOPE_MERCHANT, None)

    def merchant_query(self, name: str, query: str, page_size: int) -> dict[str, Any]:
        if name not in MERCHANT_QUERIES:
            raise ReportingError(f"{name!r} is not a Merchant Center report Kabir may read")
        url = MERCHANT_SEARCH_URL.format(id=self._merchant_id())
        body = {"query": query, "pageSize": max(1, min(page_size, MERCHANT_PAGE_SIZE_MAX))}
        return self._call("Merchant Center reports", url, SCOPE_MERCHANT, body)

    def _merchant_id(self) -> str:
        if not self._merchant.isdigit():
            raise NotConnected("no Merchant Center account id is set ([growth] merchant_account_id)")
        return self._merchant

    # --- one request ------------------------------------------------------------------------------

    def _post(self, what: str, url: str, scope: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._call(what, url, scope, body)

    def _call(
        self, what: str, url: str, scope: str, body: dict[str, Any] | None
    ) -> dict[str, Any]:
        """One authorised request: a POST with a JSON body, or a GET when there is no body."""
        token = self._token(scope)
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"authorization": f"Bearer {token}", "accept": "application/json"}
        if data is not None:
            headers["content-type"] = "application/json"
        status, raw = self._send(what, url, data, headers)
        return self._json(what, status, raw)

    def _send(
        self, what: str, url: str, data: bytes | None, headers: dict[str, str]
    ) -> tuple[int, bytes]:
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in HOSTS:
            raise ReportingError("Google reporting may only be reached over https at Google")
        method = "GET" if data is None else "POST"
        if (
            parts.hostname == MERCHANT_HOST
            and method == "POST"
            and not parts.path.endswith("/reports:search")
        ):
            raise ReportingError("Merchant Center is read-only: only reports:search may be a POST")
        request = urllib.request.Request(  # noqa: S310 - https and host checked above
            url, data=data, method=method, headers=headers
        )
        tries = GET_TRIES if method == "GET" else 1  # a read is safe to repeat; a POST is not
        for attempt in range(tries):
            try:
                return self._transport(request, self._timeout)
            except (OSError, TimeoutError) as failure:
                if attempt + 1 == tries:
                    name = type(failure).__name__
                    raise Unavailable(f"{what} could not be reached ({name})") from None
        raise Unavailable(f"{what} could not be reached")  # pragma: no cover

    def _json(self, what: str, status: int, raw: bytes) -> dict[str, Any]:
        if status != 200:  # noqa: PLR2004
            raise _status_error(what, status)
        if len(raw) > MAX_BYTES:
            raise Unavailable(f"the {what} answer is larger than {MAX_BYTES} bytes")
        try:
            reply = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise Unavailable(f"the {what} answer was not JSON") from None
        if not isinstance(reply, dict):
            raise Unavailable(f"the {what} answer was not in the expected shape")
        return reply

    # --- the access token ----------------------------------------------------------------------

    def _key(self) -> dict[str, str]:
        raw = self._credential().strip()
        if not raw:
            raise NotConnected(
                "no Google reporting key is stored on this machine (keychain: aos / "
                "google_reporting_sa)"
            )
        try:
            found = json.loads(raw)
            email, pem = str(found["client_email"]), str(found["private_key"])
        except (ValueError, KeyError, TypeError):
            raise NotConnected("the stored Google key is not a service-account JSON key") from None
        return {"email": email, "pem": pem}

    def _token(self, scope: str) -> str:
        cached = self._tokens.get(scope)
        if cached and cached[1] > self._clock() + 60:
            return cached[0]
        key = self._key()
        now = int(self._clock())
        header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        claims = _b64(
            json.dumps(
                {
                    "iss": key["email"],
                    "scope": scope,
                    "aud": TOKEN_URL,
                    "iat": now,
                    "exp": now + 3600,
                }
            ).encode()
        )
        signing = header + b"." + claims
        try:
            private = serialization.load_pem_private_key(key["pem"].encode(), password=None)
            signature = private.sign(signing, padding.PKCS1v15(), hashes.SHA256())  # type: ignore[union-attr,call-arg]
        except (ValueError, TypeError, AttributeError):
            raise NotConnected("the stored Google key has an unreadable private key") from None
        assertion = (signing + b"." + _b64(signature)).decode()
        form = urllib.parse.urlencode(
            {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}
        ).encode()
        status, raw = self._send(
            "the Google sign-in",
            TOKEN_URL,
            form,
            {"content-type": "application/x-www-form-urlencoded"},
        )
        if status in {400, 401, 403}:
            raise Refused(f"Google refused the service-account key ({status})")
        reply = self._json("the Google sign-in", status, raw)
        token = str(reply.get("access_token") or "")
        if not token:
            raise Unavailable("the Google sign-in gave no access token")
        lifetime = reply.get("expires_in")
        ttl = float(lifetime) if isinstance(lifetime, int | float) else 3000.0
        self._tokens[scope] = (token, self._clock() + ttl)
        return token


class FixtureGoogleReporting:
    """Replies read from `<folder>/<report>.json`: tests and a dry run before any key exists."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def _read(self, name: str, known: tuple[str, ...]) -> dict[str, Any]:
        if name not in known:
            raise ReportingError(f"{name!r} is not a report Kabir may read")
        path = self._folder / f"{name}.json"
        if not path.is_file():
            raise NotConnected(f"no fixture for {name} in {self._folder}")
        try:
            reply = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise Unavailable(f"fixture {path.name} could not be read") from None
        if not isinstance(reply, dict):
            raise Unavailable(f"fixture {path.name} is not a Google reply")
        return reply

    def ga4(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._read(name, GA4_REPORTS)

    def search(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._read(name, SEARCH_REPORTS)

    def merchant(self, name: str, params: dict[str, str]) -> dict[str, Any]:
        return self._read(name, MERCHANT_READS)

    def merchant_query(self, name: str, query: str, page_size: int) -> dict[str, Any]:
        return self._read(name, MERCHANT_QUERIES)
