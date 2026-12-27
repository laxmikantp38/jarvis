"""The channels a run can reach, ordered by preference, with the console last so nothing is lost.

The environment picks the adapter set, not a flag someone might forget: a development run never
constructs a real channel, so there is nothing to send through by accident.

- The bot (python-telegram-bot), when Telegram is enabled with a chat id and a stored token.
- The assistant's own account (`telegram-account`), when `[telegram] sender = "account"` and
  `[telegram_caller]` is switched on with a call target. Its credentials are read from the
  keychain at every connection, so a login done while the service runs counts at once; until
  then each send falls back to the bot.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from aos.adapters.channel.stub import StubChannel
from aos.adapters.channel.telegram_account import AccountClient
from aos.adapters.channel.telegram_account_channel import TelegramAccountChannel
from aos.adapters.channel.telegram_channel import PollWatch, TelegramChannel
from aos.adapters.notification.rate_limited import RateLimitedChannel, run_later
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.execution.approval import Outcome
from aos.entrypoints.service.media_wiring import Media
from aos.ports.channel import ACCOUNT_CHANNEL, Channel

log = logging.getLogger(__name__)

TELEGRAM_TOKEN = "telegram_token"  # noqa: S105 - the lookup name, not a secret
ACCOUNT_MARKER = "telegram-account-last-read"


def channels_for(
    settings: Settings,
    media: Media | None = None,
    waiting: Callable[[], bool] = lambda: False,
    watch: PollWatch | None = None,
) -> list[Channel]:
    """Ordered by preference. The last one always works, so nothing is lost.

    `waiting` says whether an approval waits on him: the account reads his replies only then.
    """
    console = StubChannel("console")
    if not settings.is_live:
        return [console]
    bot = _bot(settings, media, watch)
    found: list[Channel] = [] if bot is None else [bot]
    account = _account(settings, bot or console, waiting)
    if account is not None:
        found.insert(0, account)
    return [*found, console]


def account_of(channels: list[Channel]) -> Channel | None:
    return next((c for c in channels if c.name == ACCOUNT_CHANNEL), None)


def approvals_waiting(executor: Any) -> Callable[[], bool]:
    """Whether any approval is waiting on him now, read at each look."""

    def waiting() -> bool:
        now = utc_now()
        return any(r.status(now) is Outcome.PENDING for r in executor.approvals.pending())

    return waiting


def _bot(settings: Settings, media: Media | None, watch: PollWatch | None) -> Channel | None:
    if not settings.telegram.usable:
        log.info("telegram not configured; delivering to the console only")
        return None
    token = KeyringSecretStore().get(TELEGRAM_TOKEN)
    if not token:
        log.warning(
            "telegram is enabled but no token is stored; run: python run.py --set-secret %s",
            TELEGRAM_TOKEN,
        )
        return None
    telegram = TelegramChannel(
        token,
        settings.telegram.chat_id,
        media.voice.transcribe_file if media else None,
        media.voice.voice_note if media else None,
        paths.data_dir(settings.environment) / "media" / "voice",
        owner_id=settings.telegram.owner_user_id,
        watch=watch,
        signature=settings.agent_name,
    )
    return RateLimitedChannel(telegram, settings.telegram.max_per_minute, time.monotonic, run_later)


def _account(settings: Settings, fallback: Channel, waiting: Callable[[], bool]) -> Channel | None:
    caller = settings.telegram_caller
    if settings.telegram.sender != "account" or not caller.enabled:
        return None
    if not caller.call_target.strip():
        log.info("no [telegram_caller] call_target; important messages stay with the bot")
        return None
    return TelegramAccountChannel(
        AccountClient(
            KeyringSecretStore(), caller.call_target, signature=settings.agent_name
        ),
        fallback=fallback,
        waiting=waiting,
        marker=paths.state_dir(settings.environment) / ACCOUNT_MARKER,
    )
