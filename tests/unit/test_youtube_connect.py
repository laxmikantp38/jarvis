"""YouTube connection and upload safety: the sign-in state, test mode, approval, revoked tokens.

Nothing here reaches Google: the token endpoint and the channel read are replaced, the
keychain is a dict, and the config file is a temp copy.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.social import transport, youtube_oauth
from aos.adapters.social.dry_run import DryRunPublisher
from aos.adapters.social.youtube import YouTubeChannel
from aos.adapters.social.youtube_oauth import ChannelInfo
from aos.adapters.system.settings import BrandSettings
from aos.app.marketing.destinations import as_owner
from aos.app.marketing.youtube_health import YouTubeHealth
from aos.domain.marketing.asset import Asset, AssetKind
from aos.entrypoints.api.youtube_oauth_api import BAD_STATE, register_youtube_oauth_api
from aos.entrypoints.service import team_wiring
from tests.unit.test_four_workspaces import NOW, studio_with

PORT = 8765
HOST = {"host": f"127.0.0.1:{PORT}"}
SAME = {**HOST, "referer": f"http://127.0.0.1:{PORT}/workspaces/ghumr"}
CONFIG = '[[marketing.brands]]\nkey = "ghumr"\n# keep me\nyoutube = false   # flag\n'


class Secrets:
    def __init__(self) -> None:
        self.held = {"youtube_client_id": "cid", "youtube_client_secret": "csecret"}

    def get(self, name: str) -> str | None:
        return self.held.get(name)

    def set(self, name: str, value: str) -> None:
        self.held[name] = value

    def delete(self, name: str) -> None:
        self.held.pop(name, None)


def client_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Any]:
    brand = BrandSettings(key="ghumr", name="GHUMR", site="https://ghumr.in")
    config = tmp_path / "config.toml"
    config.write_text(CONFIG, encoding="utf-8")
    health = YouTubeHealth(tmp_path / "yt.json", lambda _t: None, lambda: NOW)
    runtime = SimpleNamespace(
        settings=SimpleNamespace(
            server=SimpleNamespace(host="127.0.0.1", port=PORT),
            marketing=SimpleNamespace(brand=lambda k: brand if k == "ghumr" else None),
            environment="test",
        ),
        secrets=Secrets(),
        config_file=config,
        social_health=SimpleNamespace(youtube=health),
        brand=brand,
    )
    reply = {"access_token": "acc", "refresh_token": "ref", "expires_in": 3600}
    reply["scope"] = " ".join(youtube_oauth.SCOPES)
    monkeypatch.setattr(youtube_oauth, "token_call", lambda form: dict(reply))
    channel = ChannelInfo("UC123", "GHUMR")
    monkeypatch.setattr(youtube_oauth, "my_channel", lambda token: channel)
    app = FastAPI()
    register_youtube_oauth_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False), runtime


def started_state(client: TestClient) -> str:
    response = client.get("/api/oauth/youtube/start?brand=ghumr", headers=SAME)
    assert response.status_code == 302
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(response.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == [f"http://127.0.0.1:{PORT}/api/oauth/youtube/callback"]
    return query["state"][0]


def test_a_state_is_used_once_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, runtime = client_for(tmp_path, monkeypatch)
    state = started_state(client)
    url = f"/api/oauth/youtube/callback?state={state}&code=abc"
    first = client.get(url, headers=HOST)
    assert first.status_code == 200
    assert "YouTube connected: GHUMR (UC123)" in first.text
    assert "ref" not in first.text.replace("refresh", "")  # no token in the page
    assert runtime.secrets.held["youtube_refresh_token_ghumr"] == "ref"
    assert runtime.brand.youtube is True
    written = runtime.config_file.read_text(encoding="utf-8")
    assert "youtube = true   # flag" in written and "# keep me" in written

    again = client.get(url, headers=HOST)
    assert again.status_code == 400
    assert "already used" in again.text


def test_a_wrong_state_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client, runtime = client_for(tmp_path, monkeypatch)
    started_state(client)
    response = client.get("/api/oauth/youtube/callback?state=forged&code=abc", headers=HOST)
    assert response.status_code == 400
    assert BAD_STATE.split(".")[0] in response.text
    assert "youtube_refresh_token_ghumr" not in runtime.secrets.held
    no_origin = client.get("/api/oauth/youtube/start?brand=ghumr", headers=HOST)
    assert no_origin.status_code == 403  # start is local-only


def video(tmp_path: Path) -> Any:
    studio, dry, _ = studio_with({("ghumr", "youtube")}, tmp_path)
    (tmp_path / "ghumr").mkdir(exist_ok=True)
    (tmp_path / "ghumr" / "reel.mp4").write_bytes(b"video")
    studio.assets.save(
        Asset("reel", "ghumr", AssetKind.VIDEO, "ghumr/reel.mp4", NOW, caption="Red anarkali")
    )
    return studio, dry


def test_test_mode_never_calls_youtube(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []
    monkeypatch.setattr(transport, "send", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(youtube_oauth, "token_call", lambda form: calls.append(form) or {})
    monkeypatch.setattr(team_wiring, "secret", lambda name: "x" if "youtube" in name else "")
    brand = BrandSettings(key="ghumr", name="GHUMR", site="https://ghumr.in", youtube=True)
    assert brand.publish_mode == "test"
    studio, _ = video(tmp_path)
    studio.publishers = team_wiring._publishers([brand])
    assert getattr(studio.publishers[("ghumr", "youtube")], "is_test", False)
    with as_owner():
        (result,) = studio.publishing.publish(
            "reel", ["youtube"], "appr1", approved_by="telegram", member="owner"
        )
    assert result.ok and result.mode == "test" and result.line().startswith("TEST ")
    assert calls == []


def test_an_upload_needs_telegram_or_local_screen_approval(tmp_path: Path) -> None:
    studio, dry = video(tmp_path)
    with as_owner():
        (none,) = studio.publishing.publish("reel", ["youtube"], "", member="owner")
        (other,) = studio.publishing.publish(
            "reel", ["youtube"], "appr1", approved_by="whatsapp", member="owner"
        )
    assert not none.ok and "approval on Telegram" in none.error
    assert not other.ok and "approval on Telegram" in other.error
    assert isinstance(dry[("ghumr", "youtube")], DryRunPublisher)
    assert dry[("ghumr", "youtube")].sent == []
    with as_owner():
        (local,) = studio.publishing.publish(
            "reel", ["youtube"], "appr2", approved_by="local-ui", member="owner"
        )
    assert local.ok and len(dry[("ghumr", "youtube")].sent) == 1


def test_invalid_grant_marks_the_account_unhealthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(*_args: object, **_kwargs: object) -> None:
        body = io.BytesIO(json.dumps({"error": "invalid_grant"}).encode())
        raise urllib.error.HTTPError(youtube_oauth.TOKEN_URL, 400, "Bad", {}, body)  # type: ignore[arg-type]

    monkeypatch.setattr(youtube_oauth.urllib.request, "urlopen", refused)
    alerts: list[str] = []
    health = YouTubeHealth(
        tmp_path / "yt.json", alerts.append, lambda: datetime(2026, 12, 9, tzinfo=UTC)
    )
    health.connected("ghumr", "UC123", "GHUMR", youtube_oauth.SCOPES)
    channel = YouTubeChannel(
        "cid", "csecret", "rt-fake-9f2", on_revoked=lambda m: health.revoked("ghumr", m)
    )
    first = channel.verify("vid1")
    channel.verify("vid1")
    assert not first.ok
    entry = health.get("ghumr")
    assert entry is not None and entry["healthy"] is False
    assert "invalid_grant" in entry["problem"]
    assert len(alerts) == 1  # once a day, however often it is refused
    assert "rt-fake-9f2" not in alerts[0] and "csecret" not in alerts[0]
