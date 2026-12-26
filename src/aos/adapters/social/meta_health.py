"""A read-only check of one Meta account: the token, the Page and the Instagram account.

Only GET calls, so it is safe in test mode and against the live account:
- `debug_token`, asked with the token itself: valid, type, expiry, scopes;
- the Page, with its linked Instagram business account;
- the Instagram account.
Nothing here is ever logged or returned with the token in it.
"""

from __future__ import annotations

from datetime import UTC, datetime

from aos.adapters.social.meta_graph import MetaGraph
from aos.domain.marketing.account_health import AccountHealth
from aos.ports.media import MediaError


def check_account(graph: MetaGraph, brands: tuple[str, ...], now: datetime) -> AccountHealth:
    account = f"{graph.page_id}/{graph.ig_user_id or '-'}"
    errors: list[str] = []
    token = _token(graph, errors)
    before = len(errors)
    page = _read(graph, graph.page_id, "id,name,instagram_business_account{id,username}", errors)
    link_unknown = len(errors) > before and bool(page.get("id"))
    linked = page.get("instagram_business_account")
    linked_id = str(linked.get("id", "")) if isinstance(linked, dict) else ""
    if link_unknown:
        errors.append("could not read which Instagram account the Page links to")
    ig: dict[str, object] = {}
    if graph.ig_user_id:
        ig = _read(graph, graph.ig_user_id, "id,username", errors)
    scopes = token.get("scopes")
    return AccountHealth(
        account=account,
        brands=brands,
        checked_at=now,
        token_valid=bool(token.get("is_valid")),
        token_type=str(token.get("type", "")),
        expires_at=_moment(token.get("expires_at")),
        data_access_expires_at=_moment(token.get("data_access_expires_at")),
        scopes=tuple(str(s) for s in scopes) if isinstance(scopes, list) else (),
        page_name=str(page.get("name", "")),
        page_ok=bool(page.get("id")),
        ig_username=str(ig.get("username", "")),
        ig_ok=bool(ig.get("id")),
        ig_linked=bool(graph.ig_user_id) and (link_unknown or linked_id == graph.ig_user_id),
        has_instagram=bool(graph.ig_user_id),
        errors=tuple(errors),
    )


def _token(graph: MetaGraph, errors: list[str]) -> dict[str, object]:
    try:
        data = graph.debug_self().get("data")
    except MediaError as failure:
        errors.append(f"debug_token: {failure}")
        return {}
    if not isinstance(data, dict):
        errors.append("debug_token: no data in the reply")
        return {}
    error = data.get("error")
    if isinstance(error, dict):
        errors.append(f"debug_token: {error.get('message', error)}")
    return data


def _read(graph: MetaGraph, node: str, fields: str, errors: list[str]) -> dict[str, object]:
    try:
        return graph.get(node, {"fields": fields})
    except MediaError as failure:
        if "{" in fields:  # the linked-account field needs more rights; read the node alone
            errors.append(f"{node} with linked account: {failure}")
            return _read(graph, node, "id,name", errors)
        errors.append(f"{node}: {failure}")
        return {}


def _moment(value: object) -> datetime | None:
    """Meta's epoch seconds; 0 means never."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        return None
    return datetime.fromtimestamp(value, tz=UTC)
