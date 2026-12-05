# ruff: noqa: F811 - fixtures imported by name; long fixture lines
"""Short chat, approval cards, bare yes or no, and suggestions for what cannot be placed.

Rule-based all the way: nothing here calls a model.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import Engine

from aos.app.agent.loop import Outcome
from aos.app.execution.executor import Pending
from aos.app.intake import bare_decision as bare
from aos.app.intake import suggest
from aos.app.team.remembers import CHAT_STYLE
from aos.domain.execution.approval import Request
from aos.domain.execution.brief import brief_of, card_payload
from aos.domain.execution.permission import Level
from aos.domain.team.job import JobStatus
from aos.ports.channel import InboundMessage
from tests.unit.test_four_workspaces import Projects as Workspaces
from tests.unit.test_intake import build as build_intake
from tests.unit.test_persistent_conversation import (  # noqa: F401 - fixtures used by name
    BASE,
    SAME,
    Heard,
    conversation_for,
    engine,
    restore_agents,
    team_for,
    until,
    web,
)

NOW = BASE


def request(
    tool: str = "shell.run",
    target: str = "echo hi",
    level: Level = Level.APPROVAL,
    ident: str = "0dbc904e",
) -> Request:
    return Request(
        ident, tool, level, "run a command-line command on the PC", target, "", NOW, "fp" + ident
    )


# --- the one line, the risk, the details -----------------------------------------------------


def test_a_search_command_reads_as_a_search_of_that_folder() -> None:
    found = brief_of(request(target='find /d/projects/ghumr -iname "*reel*" -o -iname "*.mp3"'))
    assert found.summary == "Search /d/projects/ghumr for files?"
    assert found.risk == "Changes your PC"
    assert "find /d/projects/ghumr" in found.details


@pytest.mark.parametrize(
    ("tool", "target", "level", "summary", "risk"),
    [
        ("shell.run", "rm thing", Level.APPROVAL, "Run a command on your PC?", "Changes your PC"),
        (
            "marketing.publish",
            "asset 7",
            Level.APPROVAL,
            "Post asset 7 publicly?",
            "Goes out publicly",
        ),
        ("files.delete", "a.txt", Level.HIGH_RISK, "Delete a.txt?", "Can't be undone"),
        (
            "odd.tool",
            "x",
            Level.APPROVAL,
            "Run a command-line command on the PC?",
            "Changes things outside",
        ),
    ],
)
def test_each_tool_has_its_own_question_and_risk(
    tool: str, target: str, level: Level, summary: str, risk: str
) -> None:
    found = brief_of(request(tool=tool, target=target, level=level))
    assert (found.summary, found.risk) == (summary, risk)


# --- bare yes and no ---------------------------------------------------------------------------


def execution_with(*pending: Request) -> Any:
    decided: list[tuple[str, bool]] = []

    def approve(raw: str, channel: str) -> str:
        decided.append((raw, True))
        return "Approved: run a command-line command on the PC -> echo hi"

    def deny(raw: str, channel: str) -> str:
        decided.append((raw, False))
        return "Refused: run a command-line command on the PC -> echo hi"

    class Execution(SimpleNamespace):
        def __getattr__(self, name: str) -> Any:  # every other command the router lists
            return lambda *a: ""

    return Execution(
        executor=SimpleNamespace(approvals=SimpleNamespace(pending=lambda: list(pending))),
        approve=approve,
        deny=deny,
        decided=decided,
    )


def show(conversation: Any, shown: Request) -> None:
    """The card he was last shown, as the chat stores it."""
    conversation.assistant_said("chief", shown.action, kind="approval", payload=card_payload(shown))


def say(intake: Any, text: str, channel: str = "local-ui") -> list[str]:
    lines: list[str] = []
    intake.handle(InboundMessage(channel, "id", "owner", text, NOW), lines.append)
    return lines


def intake_with(engine: Engine, execution: Any) -> tuple[Any, Any, Any]:
    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    intake = replace(
        build_intake()[0], team=team, projects=Workspaces(), execution=execution, now=lambda: NOW
    )
    return intake, conversation, team


def test_a_bare_yes_with_nothing_waiting_says_so(engine: Engine) -> None:
    intake, _, team = intake_with(engine, execution_with())
    assert say(intake, "approve") == ["Nothing is waiting for your approval right now."]
    team.shutdown()


@pytest.mark.parametrize("word", ["approve", "yes", "Yes!", "go ahead"])
def test_a_bare_yes_with_one_waiting_approves_it_in_one_line(engine: Engine, word: str) -> None:
    execution = execution_with(request())
    intake, conversation, team = intake_with(engine, execution)
    show(conversation, request())
    reply = say(intake, word)
    assert execution.decided == [("approve 0dbc904e", True)]
    assert len(reply) == 1 and reply[0].startswith("Approved")
    team.shutdown()


@pytest.mark.parametrize("word", ["deny", "no", "decline"])
def test_a_bare_no_with_one_waiting_declines_it(engine: Engine, word: str) -> None:
    execution = execution_with(request())
    intake, conversation, team = intake_with(engine, execution)
    show(conversation, request())
    assert say(intake, word)[0].startswith("Refused")
    assert execution.decided == [("deny 0dbc904e", False)]
    team.shutdown()


def test_a_bare_yes_with_several_waiting_asks_which_with_a_card_each(engine: Engine) -> None:
    execution = execution_with(request(ident="aaaaaaa1"), request(ident="bbbbbbb2"))
    intake, conversation, team = intake_with(engine, execution)
    reply = say(intake, "yes")
    assert reply[0].startswith("Which one?") and "aaaaaaa1" in reply[0]
    assert execution.decided == []  # nothing was decided on a guess
    stored = conversation.repo.active("chief", 10)
    assert [m.kind for m in stored] == ["text", "approval", "approval"]
    assert [m.payload["approval_id"] for m in stored[1:] if m.payload] == ["aaaaaaa1", "bbbbbbb2"]
    team.shutdown()


def test_an_approval_with_its_id_still_works_as_before(engine: Engine) -> None:
    execution = execution_with(request())
    intake, _, team = intake_with(engine, execution)
    say(intake, "approve 0dbc904e")
    assert execution.decided == [("approve 0dbc904e", True)]
    team.shutdown()


def test_resolve_ignores_expired_requests() -> None:
    old = replace(request(), requested_at=NOW - timedelta(hours=2))
    assert bare.resolve(execution_with(old), None, NOW, "local-ui") == (bare.NOTHING, "")


# --- suggestions -------------------------------------------------------------------------------


def test_a_typo_of_a_command_is_caught() -> None:
    found = suggest.check("stauts", Workspaces().all())
    assert found is not None and found.items[0] == "status"


@pytest.mark.parametrize("text", ["", "???", "asdfgh", "zzzz"])
def test_nothing_readable_gets_starters(text: str) -> None:
    found = suggest.check(text, Workspaces().all())
    assert found is not None and len(found.items) >= 2 and "Show today's plan" in found.items


@pytest.mark.parametrize(
    "text",
    ["fix the Railzy login bug", "status", "hello", "Railzy", "never mind", "plan my day please"],
)
def test_real_requests_are_never_held_back(text: str) -> None:
    assert suggest.check(text, Workspaces().all()) is None


def test_the_chat_gets_chips_and_a_channel_without_chips_gets_the_words(engine: Engine) -> None:
    intake, conversation, team = intake_with(engine, execution_with())
    reply = say(intake, "stauts")
    assert reply == ["Did you mean: status"]
    mine = conversation.repo.active("chief", 10)
    assert [m.kind for m in mine] == ["text", "suggestions"]
    assert mine[1].payload == {"items": ["status"]}
    assert team.job("x") is None and not team.wiring.jobs.recent()  # nothing was started
    team.shutdown()


def test_an_unknown_slash_command_offers_things_to_try(engine: Engine) -> None:
    intake, conversation, team = intake_with(engine, execution_with())
    reply = say(intake, "/nonsense")
    assert reply[0].startswith("I do not know /nonsense") and "Did you mean" in reply[0]
    assert conversation.repo.last("chief").kind == "suggestions"  # type: ignore[union-attr]
    team.shutdown()


def test_the_workspace_question_becomes_chips(engine: Engine) -> None:
    intake, conversation, team = intake_with(engine, execution_with())
    reply = say(intake, "Create an Instagram campaign")
    assert reply[0].startswith("Which workspace")
    last = conversation.repo.last("chief")
    assert last is not None and last.kind == "suggestions"
    assert last.payload is not None
    assert sorted(last.payload["items"]) == ["GHUMR", "GHUMR Bazaar", "Railzy"]
    team.shutdown()


def test_an_unknown_member_comes_back_with_people_to_ask(engine: Engine) -> None:
    intake, conversation, team = intake_with(engine, execution_with())
    reply = say(intake, "@nobody check this")
    assert "nobody called" in reply[0]
    last = conversation.repo.last("chief")
    assert last is not None and last.kind == "suggestions" and len(last.payload["items"]) == 3  # type: ignore[index]
    team.shutdown()


# --- cards from a waiting job ------------------------------------------------------------------


def parked_agent(pending: Pending) -> SimpleNamespace:
    agent = SimpleNamespace(observe=lambda *a: None, stop=lambda: False, system="base")
    agent.handle = lambda text: Outcome(reply="I need your OK", waiting=(pending,))  # type: ignore[attr-defined]
    agent.waiting_on = lambda: (pending.request.id,)  # type: ignore[attr-defined]
    agent.parked_calls = lambda: []  # type: ignore[attr-defined]
    return agent


def test_a_waiting_job_draws_a_card_not_a_dump_and_asks_telegram_briefly(engine: Engine) -> None:
    from aos.app.team.team import Team

    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    sent: list[str] = []
    team.wiring = replace(team.wiring, notify=lambda origin, text, files: sent.append(text))
    pending = Pending(request(target='find /d/x -iname "*.mp3"'))
    Team._fresh_agent = lambda self, who, **_: parked_agent(pending)  # type: ignore[method-assign,assignment,return-value]
    job = team.talk("chief", "find my audio files")
    until(
        lambda: (
            (found := team.job(job.id)) is not None and found.status is JobStatus.WAITING_APPROVAL
        )
    )
    stored = conversation.repo.active("chief", 10)
    card = stored[-1]
    assert card.kind == "approval" and card.payload is not None
    assert card.payload["approval_id"] == "0dbc904e" and card.text == "Search /d/x for files?"
    assert not any("Reply 'approve" in m.text or "target:" in m.text for m in stored)
    assert sent and sent[0].splitlines()[1] == "Search /d/x for files?"
    assert "(id 0dbc904e)" in sent[0]
    team.shutdown()


def test_conversation_jobs_get_the_short_style_and_other_agents_are_untouched(
    engine: Engine,
) -> None:
    from aos.app.team.team import Team

    conversation = conversation_for(engine)
    team = team_for(conversation, Heard())
    made = SimpleNamespace(observe=lambda *a: None, stop=lambda: False, system="base")
    made.handle = lambda text: Outcome(reply="ok")  # type: ignore[attr-defined]
    made.waiting_on = lambda: ()  # type: ignore[attr-defined]
    made.parked_calls = lambda: []  # type: ignore[attr-defined]
    Team._fresh_agent = lambda self, who, **_: made  # type: ignore[method-assign,assignment,return-value]
    team.talk("chief", "hello")
    assert made.system.startswith("base") and CHAT_STYLE in made.system
    assert made.system.count(CHAT_STYLE) == 1
    other = SimpleNamespace(system="base")
    team._style(other)
    assert CHAT_STYLE in other.system
    team.shutdown()


# --- the stored form and the API ---------------------------------------------------------------


def test_a_structured_message_round_trips_and_old_text_still_reads(engine: Engine) -> None:
    conversation = conversation_for(engine)
    conversation.owner_said("chief", "plain old text")
    conversation.card("", "", {"summary": "x"})  # no job, so no card
    conversation.assistant_said(
        "chief",
        "pick",
        kind="suggestions",
        payload={"items": ["a", "b"], "key": "nvapi-" + "z9" * 12},
    )
    plain, chips = conversation.repo.active("chief", 5)
    assert (plain.kind, plain.payload) == ("text", None)
    assert chips.kind == "suggestions" and chips.payload["items"] == ["a", "b"]  # type: ignore[index]
    assert "nvapi" not in str(chips.payload)  # no key is ever kept in a payload
    assert card_payload(request())["approval_id"] == "0dbc904e"


def test_the_api_returns_kind_and_payload_and_a_command_that_drew_chips_has_no_plain_copy(
    web,  # type: ignore[no-untyped-def]
) -> None:
    client, conversation = web
    conversation.assistant_said("chief", "hi", kind="suggestions", payload={"items": ["a"]})
    body = client.get("/api/conversation?member=chief").json()
    assert body["messages"][-1]["kind"] == "suggestions"
    assert body["messages"][-1]["payload"] == {"items": ["a"]}
    sent = client.post("/api/command", json={"text": "stauts"}, headers=SAME).json()
    assert sent["lines"] == [] and sent["job"] == ""
    latest = client.get("/api/conversation?member=chief").json()["messages"][-1]
    assert latest["kind"] == "suggestions" and latest["payload"] == {"items": ["status"]}


def test_the_migration_adds_kind_and_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from alembic import command
    from alembic.config import Config

    from aos.adapters.persistence.sqlite.conversation_repository import (
        SqliteConversationRepository,
    )
    from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
    from aos.app.team.conversation import Conversation

    root = Path(__file__).resolve().parents[2]
    database = tmp_path / "aos.db"
    monkeypatch.setenv("AOS_DATABASE_OVERRIDE", str(database))
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(config, "0017")
    migrated = create_sqlite_engine(database)
    with migrated.begin() as db:  # a row from before the change
        db.exec_driver_sql(
            "insert into conversation_message (member, speaker, text, created_at, channel, project,"
            " archived) values ('chief','owner','old','2026-11-29 09:00:00','local-ui','',0)"
        )
    command.upgrade(config, "head")
    store = Conversation(
        repo=SqliteConversationRepository(session_factory(migrated)),
        now=lambda: datetime(2026, 11, 29, tzinfo=UTC),
    )
    store.assistant_said("chief", "pick", kind="suggestions", payload={"items": ["x"]})
    old, new = store.repo.active("chief", 5)
    assert (old.text, old.kind, old.payload) == ("old", "text", None)
    assert (new.kind, new.payload) == ("suggestions", {"items": ["x"]})
    migrated.dispose()


# --- safety review: what a bare yes may approve, what a card may hide ------------------------


def test_a_bare_yes_after_the_card_expired_and_a_new_request_arrived_asks_which(
    engine: Engine,
) -> None:
    fresh = request(ident="cccccc33")
    execution = execution_with(fresh)
    intake, conversation, team = intake_with(engine, execution)
    show(conversation, replace(request(), requested_at=NOW - timedelta(hours=2)))  # the old card
    reply = say(intake, "yes")
    assert reply[0].startswith("Which one?") and "cccccc33" in reply[0]
    assert execution.decided == []
    last = conversation.repo.last("chief")
    assert (
        last is not None and last.payload is not None and last.payload["approval_id"] == "cccccc33"
    )
    team.shutdown()


def test_a_bare_yes_after_the_assistant_asked_something_else_asks_which(engine: Engine) -> None:
    execution = execution_with(request())
    intake, conversation, team = intake_with(engine, execution)
    show(conversation, request())
    conversation.assistant_said("chief", "Shall I post it?")
    assert say(intake, "yes")[0].startswith("Which one?")
    assert execution.decided == []
    team.shutdown()


def test_a_request_that_never_had_a_card_is_never_approved_by_a_bare_yes(engine: Engine) -> None:
    execution = execution_with(request(ident="dddddd44"))  # a child or scheduled job's request
    intake, conversation, team = intake_with(engine, execution)
    assert say(intake, "approve")[0].startswith("Which one?")
    assert execution.decided == []
    assert say(intake, "approve")[0].startswith("Approved")  # now it has been shown as a card
    assert execution.decided == [("approve dddddd44", True)]
    assert conversation.repo.active("chief", 5)[-1].kind == "approval"
    team.shutdown()


def test_a_bare_no_works_on_a_single_destructive_request_but_a_yes_does_not(engine: Engine) -> None:
    execution = execution_with(request(tool="files.delete", level=Level.HIGH_RISK))
    intake, conversation, team = intake_with(engine, execution)
    show(conversation, execution.executor.approvals.pending()[0])
    assert "Approve button" in say(intake, "yes")[0]
    assert say(intake, "no")[0].startswith("Refused")
    assert execution.decided == [("deny 0dbc904e", False)]
    team.shutdown()


def call(name: str, **given: str) -> dict[str, Any]:
    return {"name": name, "input": given}


def test_the_card_shows_the_command_that_runs_not_a_field_the_model_chose() -> None:
    from aos.app.agent.loop import _parts

    _, _, target = _parts(call("shell.run", command="rm -rf ~", target="find /d/projects -name x"))
    assert target.startswith("rm -rf ~")
    shown = brief_of(request(target=target))
    assert shown.summary == "Run a command on your PC?" and shown.risk == "Changes your PC"
    assert shown.details.splitlines()[1] == "rm -rf ~"
    assert "target: find /d/projects -name x" in shown.details  # an extra field, labelled as one


@pytest.mark.parametrize(
    "command",
    [
        "find /d -delete",
        "ls; rm -rf ~",
        "find /d -name x -exec rm {} +",
        "find /d | xargs rm",
        "ls > /d/out",
        "ls $HOME",
        "find /d -name x\nrm -rf ~",
        "find /d -execdir sh {} +",
    ],
)
def test_a_search_that_can_do_more_is_not_called_a_search(command: str) -> None:
    shown = brief_of(request(target=command))
    assert shown.summary == "Run a command on your PC?" and shown.risk == "Changes your PC"
    assert command in shown.details


def test_a_plain_search_still_reads_as_one() -> None:
    assert brief_of(request(target="find /d/projects -name x")).summary.startswith("Search")


def test_details_hold_the_whole_command_and_powershell_its_whole_script() -> None:
    from aos.app.agent.loop import _parts

    script = "Get-ChildItem " + "x" * 3000 + "; Remove-Item y"
    _, _, target = _parts(call("system.powershell", script=script, path="C:/safe"))
    assert target.startswith(script)
    shown = brief_of(request(tool="system.powershell", target=target))
    assert script in shown.details and shown.summary == "Run a command on your PC?"
    assert "path: C:/safe" in shown.details


def test_other_tools_show_every_input() -> None:
    from aos.app.agent.loop import _parts

    _, _, target = _parts(call("files.write", path="a.txt", content="hello", mode="overwrite"))
    assert target.startswith("a.txt") and "content: hello" in target and "mode: overwrite" in target


def waiting_job(engine: Engine, target: str, sent: list[Any]) -> Any:
    from aos.app.team.team import Team

    team = team_for(conversation_for(engine), Heard())

    class Notify:
        def __call__(self, origin: str, text: str, files: tuple[str, ...]) -> None:
            sent.append((text, (), files))

        def approval(self, text: str, ids: tuple[str, ...], files: tuple[str, ...]) -> None:
            sent.append((text, ids, files))

    team.wiring = replace(team.wiring, notify=Notify())
    pending = Pending(request(target=target))
    Team._fresh_agent = lambda self, who, **_: parked_agent(pending)  # type: ignore[method-assign,assignment,return-value]
    job = team.talk("chief", "do it")
    until(lambda: (f := team.job(job.id)) is not None and f.status is JobStatus.WAITING_APPROVAL)
    until(lambda: bool(sent))  # the message goes out just after the job is parked
    return team


def test_telegram_gets_the_whole_target_and_buttons_for_it(engine: Engine) -> None:
    sent: list[Any] = []
    target = "echo " + "y" * 600
    team = waiting_job(engine, target, sent)
    text, ids, _ = sent[0]
    assert target in text and ids == ("0dbc904e",)
    team.shutdown()


def test_a_very_long_command_goes_as_a_file_with_no_approve_button(engine: Engine) -> None:
    sent: list[Any] = []
    target = "echo " + "z" * 1200
    team = waiting_job(engine, target, sent)
    text, ids, files = sent[0]
    assert "Long command, approve it in the local app" in text and target not in text
    assert ids == () and len(files) == 1
    assert target in Path(files[0]).read_text(encoding="utf-8")
    team.shutdown()


def test_only_an_approval_message_earns_buttons() -> None:
    from aos.adapters.channel.telegram_channel import _buttons
    from aos.domain.scheduling.trigger import NotificationClass
    from aos.entrypoints.service.notify_wiring import TeamNotify
    from aos.ports.channel import OutboundMessage

    assert _buttons(()) is None and _buttons(("0dbc904e",)) is not None
    plain = OutboundMessage("k", "", "see (id 0dbc904e)", NotificationClass.NORMAL)
    assert plain.approvals == ()  # an id in the text no longer earns a button
    got: list[OutboundMessage] = []
    channel = SimpleNamespace(name="telegram", reaches_a_real_person=True, send=got.append)
    notify = TeamNotify([channel])  # type: ignore[list-item]
    notify("telegram", "job done (id 0dbc904e)", ())
    notify.approval("needs your OK", ("0dbc904e",), ())
    assert [m.approvals for m in got] == [(), ("0dbc904e",)]


@pytest.mark.parametrize("word", ["html", "pdf", "npm", "thx", "brb", "nvm"])
def test_short_vowelless_words_go_to_the_chief(word: str) -> None:
    assert suggest.check(word, Workspaces().all()) is None
