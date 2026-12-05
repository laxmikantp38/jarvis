"""The social accounts each workspace owns, and nothing more.

An account is a name and a place, never a credential: the token lives in the keychain under
a key that is specific to the workspace and the platform, so a business key can never be
looked up for a personal account.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Platform(StrEnum):
    YOUTUBE = "youtube"
    FACEBOOK = "facebook"
    INSTAGRAM = "instagram"


PLATFORMS = tuple(p.value for p in Platform)


def credential_key(workspace: str, platform: str) -> str:
    """The keychain name for one workspace's account on one platform."""
    if platform == Platform.YOUTUBE:
        return f"youtube_refresh_token_{workspace}"
    return f"meta_token_{workspace}"


@dataclass(frozen=True, slots=True)
class SocialAccount:
    workspace: str
    platform: str
    handle: str
    url: str
    connected: bool = False
    credential: str = ""
    """The keychain key name. Never the token itself."""

    def describe(self) -> str:
        state = "connected" if self.connected else "not connected"
        return f"{self.platform} {self.handle} ({state})"


def default_accounts() -> list[SocialAccount]:
    def account(workspace: str, platform: str, handle: str, url: str) -> SocialAccount:
        return SocialAccount(
            workspace, platform, handle, url, False, credential_key(workspace, platform)
        )

    return [
        account("ghumr", "youtube", "@Ghumr", "https://www.youtube.com/@Ghumr"),
        account("ghumr", "facebook", "ghumr.in", "https://www.facebook.com/ghumr.in"),
        account("ghumr", "instagram", "ghumr.in", "https://www.instagram.com/ghumr.in/"),
        account(
            "etu", "youtube", "@ExploreTheUnmapped", "https://www.youtube.com/@ExploreTheUnmapped"
        ),
        account(
            "etu",
            "facebook",
            "Explore The Unmapped",
            "https://www.facebook.com/profile.php?id=100088301251160",
        ),
        account(
            "etu",
            "instagram",
            "explore_the_unmapped",
            "https://www.instagram.com/explore_the_unmapped/",
        ),
    ]
