"""Talking straight to one member: their own thread, their own voice, nothing crossing over.

Same real team and real store as the persistent-conversation tests; the agents are fakes that
record what they were asked, so no model is called.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from sqlalchemy import Engine

from aos.app.team.persona import MARK, role_line, voice_of
from aos.domain.team.members import find, roster
from tests.unit.test_persistent_conversation import (
    SAME,
    Heard,
    conversation_for,
    engine,  # noqa: F401 - the fixture
    intake_for,
    restore_agents,  # noqa: F401 - the autouse fixture
    say,
    team_for,
    web,  # noqa: F401 - the fixture
)


def _name(key: str) -> str:
    who = find(roster("Assistant"), key)
    assert who is not None
    return who.name


def test_a_command_with_a_member_goes_to_that_members_thread(web: Any) -> None:  # noqa: F811
    client, conversation = web
    sent = client.post(
        "/api/command",
        json={"text": "what are you working on?", "member": "engineer"},
        headers=SAME,
    )
    assert sent.status_code == 200 and sent.json()["lines"]
    mine = conversation.repo.active("engineer", 10)
    assert [m.speaker for m in mine] == ["owner", "assistant"]
    assert mine[0].text == "what are you working on?"
    assert conversation.repo.active("chief", 10) == []
    body = client.get("/api/conversation?member=engineer").json()
    assert [m["speaker"] for m in body["messages"]] == ["you", "engineer"]


def test_the_member_gets_their_own_thread_as_context(engine: Engine) -> None:  # noqa: F811
    conversation = conversation_for(engine)
    heard = Heard()
    team = team_for(conversation, heard)
    intake = intake_for(team)
    conversation.owner_said("chief", "a private chief line")
    assert say(intake, "remember the number 42", "local-ui", member="engineer")
    say(intake, "what number was it?", "local-ui", member="engineer")
    assert "remember the number 42" in heard.requests[1]
    assert "a private chief line" not in heard.requests[1]
    assert "Your work right now" in heard.requests[1]
    team.shutdown()


def test_commands_still_route_as_commands_with_a_member(engine: Engine) -> None:  # noqa: F811
    conversation = conversation_for(engine)
    heard = Heard()
    team = team_for(conversation, heard)
    intake = intake_for(team)
    assert say(intake, "status", "local-ui", member="engineer")
    assert say(intake, "/team", "local-ui", member="engineer")
    assert heard.requests == []
    assert conversation.repo.last("engineer") is None
    team.shutdown()


def test_at_name_from_the_chief_thread_stores_in_the_members_thread_and_notes(
    engine: Engine,  # noqa: F811
) -> None:
    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    intake = intake_for(team)
    say(intake, "@engineer how is the build?", "local-ui")
    engineer = conversation.repo.active("engineer", 10)
    assert [m.speaker for m in engineer] == ["owner", "assistant"]
    assert engineer[0].text == "how is the build?"
    chief = conversation.repo.active("chief", 10)
    assert [(m.speaker, m.text) for m in chief] == [("assistant", f"Sent to {_name('engineer')}")]
    team.shutdown()


def test_at_name_inside_the_members_own_thread_adds_no_note(engine: Engine) -> None:  # noqa: F811
    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    say(intake_for(team), "@engineer hello", "local-ui", member="engineer")
    assert conversation.repo.active("chief", 10) == []
    team.shutdown()


def test_business_and_personal_threads_stay_apart(engine: Engine) -> None:  # noqa: F811
    conversation = conversation_for(engine)
    heard = Heard()
    team = team_for(conversation, heard)
    intake = intake_for(team)
    say(intake, "my latest vlog plan is secret", "local-ui", member="chief")
    say(intake, "fix the Railzy login bug", "local-ui", member="engineer")
    assert "vlog plan" not in heard.requests[1]
    say(intake, "what did I say about my latest vlog?", "local-ui", member="chief")
    assert "vlog plan" in heard.requests[2]
    team.shutdown()


def test_the_telegram_reply_starts_with_the_members_name_and_is_stored_as_telegram(
    engine: Engine,  # noqa: F811
) -> None:
    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    intake = intake_for(team)
    lines = say(intake, "@engineer how is it going?", "telegram")
    assert lines[0].startswith(f"{_name('engineer')}: ")
    assert {m.channel for m in conversation.repo.active("engineer", 10)} == {"telegram"}
    chief = say(intake, "how is it going on Railzy?", "telegram")
    assert not chief[0].startswith(f"{_name('engineer')}:")
    team.shutdown()


def test_the_member_is_told_to_answer_as_a_person(engine: Engine) -> None:  # noqa: F811
    who = find(roster("Assistant"), "engineer")
    assert who is not None
    voice = voice_of(who)
    assert voice.startswith("\n\n" + MARK + who.name)
    assert role_line(who) in voice and "never invent" in voice and "As an AI" in voice
    agent = SimpleNamespace(system="base")
    team = team_for(conversation_for(engine), Heard())
    team._style(agent, who)
    team._style(agent, who)
    assert agent.system.count(MARK) == 1
    team.shutdown()


def test_the_live_read_tells_who_posted_last_and_who_is_busy(web: Any) -> None:  # noqa: F811
    client, conversation = web
    conversation.owner_said("manager", "hello")
    conversation.assistant_said("manager", "hi there")
    body = client.get("/api/conversation/live").json()["members"]
    assert body["manager"]["speaker"] == "manager" and body["manager"]["last"] > 0
    assert body["engineer"] == {"last": 0, "speaker": "", "busy": False}
    foreign = client.get("/api/conversation/live", headers={"Host": "evil.example"})
    assert foreign.status_code == 403


def test_the_command_with_a_member_is_guarded_and_validated(web: Any) -> None:  # noqa: F811
    client, conversation = web
    body = {"text": "hello", "member": "engineer"}
    assert client.post("/api/command", json=body).status_code == 403
    elsewhere = client.post("/api/command", json=body, headers={"Origin": "http://evil.example"})
    assert elsewhere.status_code == 403
    assert conversation.repo.active("engineer", 10) == []
    unknown = client.post("/api/command", json={"text": "hi", "member": "nobody"}, headers=SAME)
    assert unknown.status_code == 404
    chief = client.post("/api/command", json={"text": "hi", "member": "chief"}, headers=SAME)
    assert chief.status_code == 200 and conversation.repo.active("chief", 10) != []
