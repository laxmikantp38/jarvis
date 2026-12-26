"""The company roles: Chief of Staff (the owner is the CEO), CTO, QA Manager, Social Media & Content Manager, Video Editor."""

from __future__ import annotations

import pytest

from aos.app.intake.workspaces import read
from aos.app.meeting.meeting import _short_title
from aos.app.team.persona import voice_of
from aos.app.team.team import TeamError
from aos.domain.team.members import find, roster
from tests.unit.test_durable_jobs import Desk, MemoryJobs, build
from tests.unit.test_four_workspaces import Projects


@pytest.fixture
def team():  # type: ignore[no-untyped-def]
    built = build(MemoryJobs(), Desk())
    yield built
    built.shutdown()


TEAM = roster("Boss Assistant")
BY = {m.key: m for m in TEAM}


def test_the_titles_and_keys() -> None:
    assert [m.key for m in TEAM] == ["chief", "assistant", "engineer", "qa", "manager", "producer", "growth"]
    assert BY["chief"].title == "Chief of Staff"
    assert BY["assistant"].title == "Personal Assistant"
    assert BY["engineer"].title == "Chief Technical Officer (CTO)"
    assert BY["qa"].title == "QA Manager"
    assert BY["manager"].title == "Social Media & Content Manager"
    assert BY["producer"].title == "Video Editor / UGC Video Editor"
    assert BY["growth"].title == "Chief Growth Officer"


def test_every_brief_frames_the_owner_as_boss_and_a_high_bar() -> None:
    for m in TEAM:
        assert "He is the owner and your boss" in m.brief, m.key
        assert "one firm recommendation" in m.brief, m.key
        assert "ghumr.in" not in m.brief.lower()
        assert "Boss Assistant" not in m.brief


def test_the_cto_can_hand_verification_to_qa(team) -> None:  # type: ignore[no-untyped-def]
    cto = BY["engineer"]
    assert cto.delegates and cto.holds("team.delegate") and cto.holds("repo.run")
    assert "QA Manager" in cto.brief
    assert "- qa: Ananya Iyer, QA Manager" in team._system_for(find(team.members, "engineer"))


def test_the_manager_hands_videos_to_the_video_editor(team) -> None:  # type: ignore[no-untyped-def]
    manager, editor = BY["manager"], BY["producer"]
    assert manager.delegates and manager.holds("team.delegate")
    assert not manager.holds("marketing.make_video")
    assert "Video Editor" in manager.brief
    assert editor.holds("marketing.make_video") and editor.holds("marketing.caption")
    system = team._system_for(find(team.members, "manager"))
    assert "- producer: Zoya Mirza, Video Editor / UGC Video Editor" in system


def test_the_video_editor_refuses_personal_work(team) -> None:  # type: ignore[no-untyped-def]
    editor = BY["producer"]
    assert editor.workspaces == ("ghumr", "bazaar", "railzy")
    assert not editor.may_work_in("etu") and not editor.may_work_in("content")
    with pytest.raises(TeamError, match="does not work on etu"):
        team.assign("producer", "plan my vlog", project="etu")
    assert team.assign("chief", "plan my vlog", project="etu").project == "etu"


def test_a_personal_request_goes_to_the_ceo() -> None:
    seen = read("Suggest five YouTube Shorts from my latest vlog", Projects().all())
    assert (seen.workspace, seen.member) == ("etu", "chief")


def test_the_conversation_voice_keeps_the_boss_framing() -> None:
    for m in TEAM:
        voice = voice_of(m)
        assert "He is the owner and your boss" in voice
        assert m.name in voice and m.title in voice


def test_meeting_minutes_name_the_short_title() -> None:
    assert _short_title("Chief Technical Officer (CTO)") == "CTO"
    assert _short_title("Video Editor / UGC Video Editor") == "Video Editor"
    assert _short_title("QA Manager") == "QA Manager"
