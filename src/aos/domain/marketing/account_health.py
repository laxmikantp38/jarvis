"""What a check of one Meta account (a Page and its Instagram) found. Never holds a token.

Several brands may share one account (GHUMR and GHUMR Bazaar post to the same Page), so a
health record names every brand it covers and is checked and alerted on once.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

PUBLISH_SCOPES = ("pages_manage_posts", "instagram_content_publish")
INSIGHTS_SCOPES = ("instagram_manage_insights", "read_insights")
EXPIRY_WARNING = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class AccountHealth:
    account: str
    """page id/instagram id, the same for every brand that shares it."""
    brands: tuple[str, ...]
    checked_at: datetime
    token_valid: bool = False
    token_type: str = ""
    expires_at: datetime | None = None
    """None: the token never expires."""
    data_access_expires_at: datetime | None = None
    scopes: tuple[str, ...] = ()
    page_name: str = ""
    page_ok: bool = False
    ig_username: str = ""
    ig_ok: bool = False
    ig_linked: bool = False
    has_instagram: bool = True
    token_rejected: bool = False
    """Meta answered a call with code 190 since the last good check."""
    errors: tuple[str, ...] = field(default_factory=tuple)

    @property
    def missing_publish(self) -> tuple[str, ...]:
        wanted = PUBLISH_SCOPES if self.has_instagram else PUBLISH_SCOPES[:1]
        return tuple(s for s in wanted if s not in self.scopes)

    @property
    def missing_insights(self) -> tuple[str, ...]:
        return tuple(s for s in INSIGHTS_SCOPES if s not in self.scopes)

    def problems(self, now: datetime) -> list[tuple[str, str]]:
        """(code, sentence) for each thing worth telling him about; empty when healthy.

        Missing insights scopes are not here: numbers just read as "not available" until the
        token is regenerated, which is not urgent.
        """
        found: list[tuple[str, str]] = []
        if self.token_rejected:
            found.append(("token-190", "Meta refused the token (code 190); it must be renewed"))
        if not self.token_valid:
            found.append(("token-invalid", "the token is not valid"))
        elif self.expires_at is not None and self.expires_at <= now:
            found.append(("token-expired", f"the token expired on {self.expires_at:%d %b %Y}"))
        elif self.expires_at is not None and self.expires_at - now <= EXPIRY_WARNING:
            found.append(("token-expiring", f"the token expires on {self.expires_at:%d %b %Y}"))
        if self.token_valid and self.missing_publish:
            found.append(
                ("publish-scopes", "missing publish permission: " + ", ".join(self.missing_publish))
            )
        if not self.page_ok:
            found.append(("page", "the Facebook Page cannot be read"))
        if self.has_instagram and not self.ig_ok:
            found.append(("instagram", "the Instagram account cannot be read"))
        elif self.has_instagram and not self.ig_linked:
            found.append(("instagram-link", "the Instagram account is not linked to the Page"))
        return found

    def healthy(self, now: datetime) -> bool:
        return not self.problems(now)

    def summary(self, now: datetime) -> str:
        expiry = (
            "never expires" if self.expires_at is None else f"expires {self.expires_at:%d %b %Y}"
        )
        lines = [
            f"Meta account {self.account} ({', '.join(self.brands)})",
            f"  token: {'valid' if self.token_valid else 'NOT valid'}, "
            f"{self.token_type or 'type unknown'}, {expiry}",
            f"  page: {self.page_name or '-'} ({'ok' if self.page_ok else 'unreadable'})",
        ]
        if self.has_instagram:
            link = "linked" if self.ig_linked else "NOT linked"
            state = "ok" if self.ig_ok else "unreadable"
            lines.append(f"  instagram: @{self.ig_username or '-'} ({state}, {link} to the Page)")
        lines.append(
            "  publish scopes: "
            + ("ok" if not self.missing_publish else "missing " + ", ".join(self.missing_publish))
        )
        lines.append(
            "  insights scopes: "
            + ("ok" if not self.missing_insights else "missing " + ", ".join(self.missing_insights))
        )
        problems = self.problems(now)
        lines.append("  health: " + ("ok" if not problems else "; ".join(p for _, p in problems)))
        lines.extend(f"  note: {e}" for e in self.errors)
        return "\n".join(lines)

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        for key in ("checked_at", "expires_at", "data_access_expires_at"):
            value = data[key]
            data[key] = value.isoformat() if isinstance(value, datetime) else None
        data["missing_publish"] = list(self.missing_publish)
        data["missing_insights"] = list(self.missing_insights)
        return data
