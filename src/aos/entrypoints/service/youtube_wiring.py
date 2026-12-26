"""Composition for the YouTube connection: its health watch, and where to reconnect.

The watch reads the client id and secret and each brand's refresh token from the keychain
only when it checks, and keeps nothing but the channel's id, title and health in its state
file (beside the Meta one).
"""

from __future__ import annotations

from collections.abc import Callable

from aos.adapters.social.youtube_oauth import (
    CLIENT_ID_KEY,
    CLIENT_SECRET_KEY,
    GoogleOAuth,
    check_connection,
    refresh_key,
)
from aos.adapters.system.settings import Settings
from aos.app.marketing.youtube_health import Checked, YouTubeHealth
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.entrypoints.service.keychain import secret

HEALTH_FILE = "youtube-health.json"


def youtube_health(settings: Settings, notify: Callable[[str], None]) -> YouTubeHealth:
    return YouTubeHealth(
        state_file=paths.state_dir(settings.environment) / HEALTH_FILE,
        notify=notify,
        now=utc_now,
        check=check_brand,
        reconnect=lambda brand: (
            "Reconnect: open the app → the workspace's Settings → Social accounts → "
            "Reconnect YouTube."
        ),
    )


def check_brand(brand: str) -> Checked | None:
    """GETs only: a token refresh, tokeninfo and channels.list. None when no token is stored."""
    refresh = secret(refresh_key(brand))
    client, client_secret = secret(CLIENT_ID_KEY), secret(CLIENT_SECRET_KEY)
    if not (refresh and client and client_secret):
        return None
    found = check_connection(GoogleOAuth(client, client_secret), refresh)
    channel = found.channel
    return Checked(
        ok=found.ok,
        channel_id=channel.id if channel else "",
        channel_title=channel.title if channel else "",
        scopes=found.scopes,
        revoked=found.revoked,
        problem=found.problem,
    )
