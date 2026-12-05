"""Connection test for a provider: can the key list models?"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from dataclasses import replace

from aos.domain.ai.registry import Kind, ProbeResult, Provider

TIMEOUT = 20
ANTHROPIC_MODELS = "https://api.anthropic.com/v1/models?limit=100"
ANTHROPIC_VERSION = "2023-06-01"
ELEVEN_VOICES = "https://api.elevenlabs.io/v1/voices"


def probe(provider: Provider, key: str) -> ProbeResult:
    if not key:
        return ProbeResult(ok=False, message="no key is stored for this provider")
    if provider.kind is Kind.ELEVENLABS:
        found = _list(ELEVEN_VOICES, {"xi-api-key": key}, key)
        # The voice list is the one free call a restricted key may always make.
        return (
            replace(found, message="connected, the voice list is readable") if found.ok else found
        )
    if provider.kind is Kind.ANTHROPIC:
        headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
        return _list(ANTHROPIC_MODELS, headers, key)
    url = provider.base_url.rstrip("/") + "/models"
    return _list(url, {"Authorization": f"Bearer {key}"}, key)


def _list(url: str, headers: dict[str, str], key: str) -> ProbeResult:
    request = urllib.request.Request(  # noqa: S310 - scheme validated when saved
        url, headers={**headers, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            payload = json.load(response)
    except urllib.error.HTTPError as failure:
        detail = failure.read().decode("utf-8", "replace").replace(key, "[hidden]")[:200]
        return ProbeResult(ok=False, message=f"HTTP {failure.code}: {detail}")
    except (OSError, http.client.HTTPException, ValueError) as failure:
        text = str(failure).replace(key, "[hidden]")
        return ProbeResult(ok=False, message=f"could not reach the provider: {text}")
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        items = []
    ids = sorted(str(i["id"]) for i in items if isinstance(i, dict) and i.get("id"))
    return ProbeResult(ok=True, message=f"connected, {len(ids)} models listed", models=tuple(ids))
