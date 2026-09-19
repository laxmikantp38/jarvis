"""Reading and listing files, confined to roots that were configured.

The confinement is the interesting part. A path is resolved and then checked
to be inside a root, which catches `..`, a symlink pointing out, and an
absolute path that simply ignores the root - all three of which look like an
ordinary read until the moment they are not.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aos.ports.execution import ToolResult

# Enough to understand a file, not enough to pull a database into a prompt.
MAX_BYTES = 200_000
MAX_ENTRIES = 500


@dataclass(frozen=True)
class _Confined:
    roots: tuple[Path, ...]

    def resolve(self, raw: str) -> Path:
        candidate = Path(raw).expanduser()
        for root in self.roots:
            resolved = (
                (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
            )
            if resolved == root or root in resolved.parents:
                return resolved
        msg = f"{raw} is outside every configured root"
        raise PermissionError(msg)


@dataclass(frozen=True)
class ReadFile:
    roots: tuple[Path, ...]

    @property
    def name(self) -> str:
        return "files.read"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            path = _Confined(self.roots).resolve(inputs["path"])
        except KeyError:
            return ToolResult(ok=False, error="no path given", stage="inputs")
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")

        if not path.is_file():
            return ToolResult(ok=False, error=f"{path} is not a file", stage="open")

        size = path.stat().st_size
        if size > MAX_BYTES:
            return ToolResult(
                ok=False,
                error=f"{path.name} is {size} bytes, over the {MAX_BYTES} limit",
                stage="open",
            )
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as failure:
            return ToolResult(ok=False, error=str(failure), stage="read")
        return ToolResult(ok=True, outputs={"content": content, "path": str(path)})


@dataclass(frozen=True)
class ListFiles:
    roots: tuple[Path, ...]

    @property
    def name(self) -> str:
        return "files.list"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            path = _Confined(self.roots).resolve(inputs.get("path", "."))
        except PermissionError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="confinement")

        if not path.is_dir():
            return ToolResult(ok=False, error=f"{path} is not a directory", stage="open")

        entries = sorted(
            f"{child.name}/" if child.is_dir() else child.name
            for child in list(path.iterdir())[:MAX_ENTRIES]
        )
        return ToolResult(ok=True, outputs={"entries": "\n".join(entries), "path": str(path)})
