"""The lowest level that sends: test mode refuses public writes before any call is made.

Also the comment methods of each platform and the story picture. No network, ever: `urlopen`
is replaced with something that fails the test if it is called when it must not be.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest
from PIL import Image

from aos.adapters.media.story_card import SIZE, compose
from aos.adapters.social import meta_graph, transport
from aos.adapters.social.dry_run import DryRunPublisher
from aos.adapters.social.meta import FacebookPage, Instagram, MetaGraph
from aos.adapters.social.transport import GraphError, Reply
from aos.adapters.social.youtube import YouTubeChannel
from aos.ports.comment import Commenter
from aos.ports.media import MediaError


@pytest.fixture(autouse=True)
def guard_back_to_default() -> Iterator[None]:
    before = transport.public_writes_allowed()
    yield
    transport.allow_public_writes(before)


class Wire:
    """A stand-in for urlopen that records what would have gone out."""

    def __init__(self) -> None:
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float = 0) -> Any:
        self.requests.append(request)
        raise AssertionError("a request reached the network")


def request(url: str, method: str = "POST") -> urllib.request.Request:
    return transport.https_request(url, data=b"x" if method != "GET" else None, method=method)


@pytest.mark.parametrize("url", [
    "https://graph.facebook.com/v26.0/123/feed",
    "https://graph.facebook.com/v26.0/m1/comments",
    "https://graph-video.facebook.com/v26.0/123/videos",
    "https://rupload.facebook.com/ig-api-upload/v26.0/c1",
    "https://graph.instagram.com/v26.0/1/media_publish",
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable",
    "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet",
    "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
])
def test_the_default_refuses_every_public_write_before_the_network(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    transport.allow_public_writes(False)
    wire = Wire()
    monkeypatch.setattr(urllib.request, "urlopen", wire)
    with pytest.raises(MediaError, match="test mode"):
        transport.send(request(url))
    assert wire.requests == []


def test_reads_and_oauth_are_not_blocked_in_test_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    transport.allow_public_writes(False)
    wire = Wire()
    monkeypatch.setattr(urllib.request, "urlopen", wire)
    for call in (request("https://graph.facebook.com/v26.0/1?fields=id", "GET"),
                 request("https://www.googleapis.com/youtube/v3/videos?id=1", "GET"),
                 request("https://oauth2.googleapis.com/token")):
        with pytest.raises(AssertionError, match="reached the network"):
            transport.send(call)
    assert len(wire.requests) == 3


def test_live_mode_opens_it(monkeypatch: pytest.MonkeyPatch) -> None:
    transport.allow_public_writes(True)
    wire = Wire()
    monkeypatch.setattr(urllib.request, "urlopen", wire)
    with pytest.raises(AssertionError):
        transport.send(request("https://graph.facebook.com/v26.0/123/feed"))
    assert len(wire.requests) == 1


def test_the_switch_starts_closed() -> None:
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("transport_fresh_copy", transport.__file__)
    assert spec is not None and spec.loader is not None
    fresh = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = fresh
    try:
        spec.loader.exec_module(fresh)  # a separate copy: the real module is left alone
        assert fresh.public_writes_allowed() is False
    finally:
        del sys.modules[spec.name]


def test_the_wiring_sets_the_guard_from_config(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from aos.entrypoints.service import team_wiring

    monkeypatch.setattr(team_wiring, "secret", lambda name: "")
    brands = [SimpleNamespace(key="ghumr", publish_mode="test", facebook_page_id="",
                              instagram_user_id="", youtube=False)]
    team_wiring._publishers(brands)  # type: ignore[arg-type]
    assert transport.public_writes_allowed() is False
    brands[0].publish_mode = "live"
    team_wiring._publishers(brands)  # type: ignore[arg-type]
    assert transport.public_writes_allowed() is True


def test_a_comment_in_test_mode_dies_in_the_transport_and_calls_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport.allow_public_writes(False)
    wire = Wire()
    monkeypatch.setattr(urllib.request, "urlopen", wire)
    graph = MetaGraph("111", "tok-never-printed", "222")
    for publisher in (Instagram(graph), FacebookPage(graph)):
        done = publisher.comment("m1", "hello")
        assert done.ok is False and "test mode" in done.error
    assert wire.requests == []


def sent_to(monkeypatch: pytest.MonkeyPatch, reply: bytes | Exception) -> list[urllib.request.Request]:
    seen: list[urllib.request.Request] = []

    def fake(req: urllib.request.Request, timeout: float = 0) -> Reply:
        seen.append(req)
        if isinstance(reply, Exception):
            raise reply
        return Reply(200, {}, reply)

    monkeypatch.setattr(meta_graph, "send", fake)
    return seen


def test_instagram_and_facebook_comment_on_the_media_id(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = sent_to(monkeypatch, b'{"id": "c-9"}')
    graph = MetaGraph("111", "tok", "222")
    graph.sleep = lambda _s: None
    for publisher in (Instagram(graph), FacebookPage(graph)):
        done = publisher.comment("m1", "Shop \u20b91,979")
        assert done.ok and done.comment_id == "c-9"
    assert [r.full_url.split("/v26.0/")[1] for r in seen] == ["m1/comments", "m1/comments"]
    assert all(r.get_method() == "POST" for r in seen)
    assert "message=Shop" in (seen[0].data or b"").decode()


def test_a_permission_refusal_on_meta_is_manual_not_a_failure_to_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = sent_to(monkeypatch, GraphError("(#200) permission", status=403, code=200))
    graph = MetaGraph("111", "tok", "222")
    done = Instagram(graph).comment("m1", "hi")
    assert done.ok is False and done.manual is True and len(seen) == 1


def test_a_lost_answer_is_uncertain_and_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = sent_to(monkeypatch, GraphError("could not reach", network=True))
    graph = MetaGraph("111", "tok", "222")
    graph.sleep = lambda _s: None
    done = FacebookPage(graph).comment("m1", "hi")
    assert done.ok is False and done.uncertain is True and len(seen) == 1  # final: never repeated


def youtube(monkeypatch: pytest.MonkeyPatch, outcome: Any) -> tuple[YouTubeChannel, list[Any]]:
    channel = YouTubeChannel("id", "secret", "refresh")
    calls: list[Any] = []

    def fake_call(build: Any) -> Reply:
        built = build({"Authorization": "Bearer t"})
        calls.append(built)
        if isinstance(outcome, Exception):
            raise outcome
        return Reply(200, {}, json.dumps(outcome).encode())

    monkeypatch.setattr(channel, "_call", fake_call)
    return channel, calls


def test_youtube_comments_through_comment_threads(monkeypatch: pytest.MonkeyPatch) -> None:
    channel, calls = youtube(monkeypatch, {"id": "yc-1"})
    done = channel.comment("vid1", "Shop here")
    assert done.ok and done.comment_id == "yc-1"
    body = json.loads(calls[0].data)
    assert body["snippet"]["videoId"] == "vid1"
    assert body["snippet"]["topLevelComment"]["snippet"]["textOriginal"] == "Shop here"
    assert calls[0].full_url.endswith("/commentThreads?part=snippet")


def test_youtube_without_the_scope_is_manual_required(monkeypatch: pytest.MonkeyPatch) -> None:
    channel, _ = youtube(monkeypatch, GraphError("HTTP 403: insufficient permissions", status=403))
    done = channel.comment("vid1", "Shop here")
    assert done.ok is False and done.manual is True and "force-ssl" in done.error


def test_publishers_and_dry_run_are_commenters_and_dry_run_sends_nothing() -> None:
    assert isinstance(DryRunPublisher("instagram"), Commenter)
    assert isinstance(Instagram(MetaGraph("1", "t", "2")), Commenter)
    assert isinstance(FacebookPage(MetaGraph("1", "t", "2")), Commenter)
    assert isinstance(YouTubeChannel("a", "b", "c"), Commenter)
    dry = DryRunPublisher("facebook")
    assert dry.comment("TEST-1", "hi").comment_id.startswith("TEST-")
    assert dry.comments == [("TEST-1", "hi")]


def test_the_story_picture_is_vertical_with_a_dark_foot_for_the_words() -> None:
    frame = Image.new("RGB", (540, 960), (240, 240, 240))
    story = compose(frame, name="Romansilk Anarkali Set with Dupatta in Maroon and Teal",
                    price="1,979", sizes="XS\u2013XXL")
    assert story.size == SIZE == (1080, 1920)
    assert story.getpixel((540, 40)) == (240, 240, 240)  # the top is the reel frame, untouched
    assert sum(story.getpixel((540, 1900))) < 120  # the foot is darkened under the text
    assert story.getbbox() is not None
