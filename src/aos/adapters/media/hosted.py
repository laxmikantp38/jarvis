"""The stdlib HTTP the hosted media providers share.

Hosted image and video models all want the same few things - JSON in and out,
a multipart upload, a file pulled down from a returned URL - and every failure
has to surface as a MediaError carrying the provider's own words, so the chain
can try the next provider and the operator can see why this one said no.
"""

from __future__ import annotations

import base64
import json
import logging
import secrets
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from aos.ports.media import MediaError

log = logging.getLogger(__name__)

type Upload = tuple[str, str, bytes]
"""(form field, file name, content)."""

MAGIC = (
    (b"\x89PNG", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF8", "image/gif"),
    (b"RIFF", "image/webp"),
)


def call(
    url: str,
    headers: dict[str, str],
    data: bytes | None = None,
    timeout: float = 120,
) -> bytes:
    """One request, GET without `data` and POST with it. Raises MediaError on any failure."""
    if urllib.parse.urlparse(url).scheme != "https":
        msg = f"refusing a non-https provider URL: {url}"
        raise MediaError(msg)
    request = urllib.request.Request(url, data=data, headers=headers)  # noqa: S310 - https only
    try:
        # https is enforced above; the URL is a provider constant or one the
        # provider itself just handed back.
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            body: bytes = response.read()
            return body
    except urllib.error.HTTPError as failure:
        detail = failure.read().decode(errors="replace")[:500]
        msg = f"{urllib.parse.urlparse(url).netloc} refused ({failure.code}): {detail}"
        raise MediaError(msg) from failure
    except (urllib.error.URLError, TimeoutError) as failure:
        msg = f"could not reach {urllib.parse.urlparse(url).netloc}: {failure}"
        raise MediaError(msg) from failure


def call_json(
    url: str,
    headers: dict[str, str],
    body: dict[str, object] | None = None,
    timeout: float = 120,
) -> dict[str, object]:
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers = {**headers, "Content-Type": "application/json"}
    return parse_json(call(url, headers, data, timeout), url)


def parse_json(raw: bytes, source: str) -> dict[str, object]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as failure:
        msg = f"{source} answered with something other than JSON: {raw[:200]!r}"
        raise MediaError(msg) from failure
    if not isinstance(payload, dict):
        msg = f"{source} answered with {type(payload).__name__}, not an object"
        raise MediaError(msg)
    return payload


def download(url: str, out: Path, timeout: float = 300) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(call(url, {"User-Agent": "aos-media/1.0"}, timeout=timeout))
    return out


def mime_of(data: bytes) -> str:
    for magic, mime in MAGIC:
        if data.startswith(magic):
            return mime
    return "application/octet-stream"


def extension_of(mime: str) -> str:
    return {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif"}.get(mime, ".webp")


def data_uri(path: Path) -> str:
    """A local file inline, for providers that take a URL but accept data: URLs."""
    data = path.read_bytes()
    return f"data:{mime_of(data)};base64,{base64.b64encode(data).decode()}"


def multipart(fields: dict[str, str], files: list[Upload]) -> tuple[bytes, str]:
    """A multipart/form-data body and its content type; stdlib has no encoder."""
    boundary = f"----aos{secrets.token_hex(12)}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    for name, filename, content in files:
        head = (
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{name}"; filename="{filename}"\r\nContent-Type: {mime_of(content)}\r\n\r\n'
        )
        parts.append(head.encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def dig(payload: object, *path: str | int) -> object:
    """payload[a][b][0]... or None, without a KeyError ladder at every call site."""
    node = payload
    for step in path:
        if isinstance(step, int) and isinstance(node, list) and -len(node) <= step < len(node):
            node = node[step]
        elif isinstance(step, str) and isinstance(node, dict):
            node = node.get(step)
        else:
            return None
    return node
