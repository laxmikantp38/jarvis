"""Meta connection health: checked at service start and in the daily run, never on a timer.

Each distinct account is checked once, however many brands share it, and the result (no
secrets) is kept in a small state file the UI can read. He is told on Telegram when the
token is invalid, expired or within 7 days of expiring, when a publish permission is
missing, or when Meta answers any call with code 190 - once per problem per day, in one
message for all the brands on that account.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from aos.app.marketing.youtube_health import YouTubeHealth
from aos.domain.marketing.account_health import AccountHealth

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Account:
    """One Page (and Instagram account), the brands posting to it, and how to check it."""

    key: str
    brands: tuple[str, ...]
    check: Callable[[datetime], AccountHealth]


class SocialHealth:
    def __init__(
        self,
        accounts: Callable[[], list[Account]],
        state_file: Path,
        notify: Callable[[str], None],
        now: Callable[[], datetime],
    ) -> None:
        self._accounts = accounts
        self._file = state_file
        self._notify = notify
        self._now = now
        self._lock = threading.Lock()
        self.youtube: YouTubeHealth | None = None
        """The YouTube channels, checked in the same run (see youtube_health)."""

    def run(self) -> list[AccountHealth]:
        """Check every account now; alert on what is new today. Never raises."""
        now = self._now()
        found: list[AccountHealth] = []
        for account in self._accounts():
            try:
                health = account.check(now)
            except Exception as failure:  # one account failing never stops the others
                log.warning("Meta health check of %s failed", account.key, exc_info=True)
                health = AccountHealth(
                    account.key, account.brands, now, errors=(f"check failed: {failure}",)
                )
            found.append(health)
            self._store(health)
            self._alert(health, now)
        if self.youtube is not None:
            self.youtube.run()
        return found

    def check_in_background(self) -> None:
        """For service start: one short-lived thread, so startup never waits on Meta."""
        threading.Thread(target=self.run, name="meta-health", daemon=True).start()

    def token_rejected(self, brand: str, message: str) -> None:
        """Meta answered code 190 for this brand: mark its account unhealthy and alert."""
        now = self._now()
        account = next((a for a in self._accounts() if brand in a.brands), None)
        if account is None:
            return
        held = self.last().get(account.key)
        base = held or AccountHealth(account.key, account.brands, now)
        health = replace(base, token_rejected=True, checked_at=now, errors=(message[:300],))
        self._store(health)
        self._alert(health, now)

    def last(self) -> dict[str, AccountHealth]:
        """What the last checks found, by account."""
        data = self._read().get("accounts", {})
        found: dict[str, AccountHealth] = {}
        for key, raw in data.items() if isinstance(data, dict) else []:
            if isinstance(raw, dict):
                found[key] = _health(raw)
        return found

    def report(self) -> str:
        now = self._now()
        held = self.last()
        meta = (
            "\n\n".join(h.summary(now) for h in held.values())
            if held
            else "No Meta account has been checked yet."
        )
        return f"{meta}\n\n{self.youtube.report()}" if self.youtube is not None else meta

    # --- state ---------------------------------------------------------------

    def _alert(self, health: AccountHealth, now: datetime) -> None:
        day = now.date().isoformat()
        with self._lock:
            state = self._read()
            sent = state.setdefault("alerted", {})
            fresh = [
                (code, text)
                for code, text in health.problems(now)
                if sent.get(f"{health.account}:{code}") != day
            ]
            if not fresh:
                return
            for code, _ in fresh:
                sent[f"{health.account}:{code}"] = day
            self._write(state)
        brands = ", ".join(health.brands)
        lines = "\n".join(f"- {text}" for _, text in fresh)
        try:
            self._notify(
                f"Meta account for {brands} needs attention:\n{lines}\n"
                "Posts to it may fail until this is fixed."
            )
        except Exception:
            log.warning("could not send the Meta health alert", exc_info=True)

    def _store(self, health: AccountHealth) -> None:
        with self._lock:
            state = self._read()
            state.setdefault("accounts", {})[health.account] = health.to_dict()
            self._write(state)

    def _read(self) -> dict[str, dict[str, object]]:
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, state: dict[str, dict[str, object]]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        temp.replace(self._file)


def _health(raw: dict[str, object]) -> AccountHealth:
    def moment(key: str) -> datetime | None:
        value = raw.get(key)
        return datetime.fromisoformat(value) if isinstance(value, str) and value else None

    def texts(key: str) -> tuple[str, ...]:
        value = raw.get(key)
        return tuple(str(v) for v in value) if isinstance(value, list) else ()

    return AccountHealth(
        account=str(raw.get("account", "")),
        brands=texts("brands"),
        checked_at=moment("checked_at") or datetime.min,
        token_valid=bool(raw.get("token_valid")),
        token_type=str(raw.get("token_type", "")),
        expires_at=moment("expires_at"),
        data_access_expires_at=moment("data_access_expires_at"),
        scopes=texts("scopes"),
        page_name=str(raw.get("page_name", "")),
        page_ok=bool(raw.get("page_ok")),
        ig_username=str(raw.get("ig_username", "")),
        ig_ok=bool(raw.get("ig_ok")),
        ig_linked=bool(raw.get("ig_linked")),
        has_instagram=bool(raw.get("has_instagram", True)),
        token_rejected=bool(raw.get("token_rejected")),
        errors=texts("errors"),
    )
