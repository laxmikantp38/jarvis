"""Image blocks in a turn: whether there are any, and the turn without them."""

from __future__ import annotations

NO_SIGHT = "[image not shown: no model that can see images is set up]"


def _is_image(block: object) -> bool:
    return isinstance(block, dict) and block.get("type") in {"image", "image_url"}


def has_image(messages: list[dict[str, object]]) -> bool:
    """Whether any message, or any tool result inside one, carries an image block."""

    def seen(content: object) -> bool:
        if not isinstance(content, list):
            return False
        return any(
            _is_image(b) or (isinstance(b, dict) and seen(b.get("content"))) for b in content
        )

    return any(seen(m.get("content")) for m in messages)


def without_images(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    """The same turn with every image replaced by a note, so a text-only model knows."""

    def clean(content: object) -> object:
        if not isinstance(content, list):
            return content
        out: list[object] = []
        for block in content:
            if _is_image(block):
                out.append({"type": "text", "text": NO_SIGHT})
            elif isinstance(block, dict) and isinstance(block.get("content"), list):
                out.append({**block, "content": clean(block["content"])})
            else:
                out.append(block)
        return out

    return [{**m, "content": clean(m.get("content"))} for m in messages]
