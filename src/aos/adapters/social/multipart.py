"""multipart/form-data in the standard library, for APIs that want a file field.

The whole body is built in memory. That is fine for posts and short reels (tens
of MB); anything bigger should go through a resumable upload instead.
"""

from __future__ import annotations

import mimetypes
import secrets
from pathlib import Path


def encode(
    fields: dict[str, str], file_field: str = "", path: Path | None = None
) -> tuple[bytes, str]:
    """Return (body, content-type header value) for the fields and optional file."""
    boundary = f"----aos{secrets.token_hex(16)}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(_part_header(boundary, f'name="{_quoted(name)}"'))
        chunks.append(value.encode("utf-8"))
        chunks.append(b"\r\n")
    if file_field and path is not None:
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        disposition = f'name="{_quoted(file_field)}"; filename="{_quoted(path.name)}"'
        chunks.append(_part_header(boundary, disposition, mime))
        chunks.append(path.read_bytes())
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _part_header(boundary: str, disposition: str, mime: str = "") -> bytes:
    lines = [f"--{boundary}", f"Content-Disposition: form-data; {disposition}"]
    if mime:
        lines.append(f"Content-Type: {mime}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")


def _quoted(value: str) -> str:
    # A quote or newline in a name would end the header early.
    return value.replace("\\", "\\\\").replace('"', "%22").replace("\r", " ").replace("\n", " ")
