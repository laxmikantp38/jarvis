"""The deterministic parser: what is a short computer command, and the near misses."""

from __future__ import annotations

import pytest

from aos.app.computer.parser import parse


@pytest.mark.parametrize(
    ("said", "tool", "inputs"),
    [
        ("open chrome", "desktop.open", {"app": "chrome"}),
        ("Please open Chrome.", "desktop.open", {"app": "chrome"}),
        ("chrome kholo", "desktop.open", {"app": "chrome"}),
        ("open youtube", "browser.open", {"url": "youtube.com"}),
        ("ghumr.in kholo", "browser.open", {"url": "ghumr.in"}),
        (
            "play bollywood songs from 2011",
            "media.play",
            {"query": "bollywood songs from 2011", "kind": "song"},
        ),
        ("arijit ke gaane bajao", "media.play", {"query": "arijit ke gaane", "kind": "song"}),
        ("gaana chalao", "media.play", {"query": "hindi songs", "kind": "song"}),
        ("pause", "media.control", {"action": "pause"}),
        ("roko", "media.control", {"action": "pause"}),
        ("music band karo", "media.control", {"action": "pause"}),
        ("stop the music", "media.control", {"action": "pause"}),
        ("resume", "media.control", {"action": "resume"}),
        ("next song", "media.control", {"action": "next"}),
        ("agla gaana", "media.control", {"action": "next"}),
        ("another one", "media.control", {"action": "next"}),
        ("volume kam karo", "media.control", {"action": "volume", "value": "down"}),
        ("mute", "media.control", {"action": "mute", "value": "on"}),
        ("close it", "desktop.window", {"app": "", "action": "close"}),
        ("band karo", "desktop.window", {"app": "", "action": "close"}),
        ("close chrome", "desktop.window", {"app": "chrome", "action": "close"}),
        ("chrome band karo", "desktop.window", {"app": "chrome", "action": "close"}),
        ("minimise notepad", "desktop.window", {"app": "notepad", "action": "minimise"}),
        ("close the tab", "browser.close", {}),
    ],
)
def test_short_orders_are_read(said: str, tool: str, inputs: dict[str, str]) -> None:
    command = parse(said)
    assert command is not None, said
    assert (command.tool, command.inputs) == (tool, inputs)


@pytest.mark.parametrize(
    "said",
    [
        "don't open Chrome",
        "don\u2019t open chrome",
        "chrome mat kholo",
        "I was playing cricket",
        "close the deal with the supplier",
        "close the deal",
        "open a pull request",
        "open the PR",
        "open chrome and check my mail",
        "can you open chrome?",
        'he said "open chrome"',
        "open chrome\nthen send the file",
        "stop",
        "yes",
        "next",
        "pause 1a2b3c4d",
        "play it safe",
        "open a new task for Kiara",
        "Meera, open the marketing plan",
        "what is playing",
        "",
    ],
)
def test_near_misses_go_the_usual_way(said: str) -> None:
    assert parse(said) is None


def test_bare_next_means_the_next_song_only_while_music_was_last() -> None:
    assert parse("next", playing=True) is not None
    assert parse("next") is None


def test_the_configured_name_may_lead_the_words() -> None:
    command = parse("Nova, open chrome", name="Nova")
    assert command is not None and command.tool == "desktop.open"
