"""Alarms & Scheduler: one-time, monthly, snooze, restart, channels and the HTTP form."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.scheduling.alarms import AlarmError, AlarmService
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.domain.scheduling.recurrence import EVERY_DAY, Recurrence, following
from aos.domain.scheduling.trigger import Channel, Kind, NotificationClass, Trigger
from aos.entrypoints.api.alarms_api import register_alarms_api
from aos.ports.notification import NotificationRequest

KOLKATA = ZoneInfo("Asia/Kolkata")
SAME = {"Origin": "http://127.0.0.1:8765"}


class Triggers:
    def __init__(self, triggers: list[Trigger] | None = None) -> None:
        self.by_key = {t.key: t for t in triggers or []}

    def all(self) -> list[Trigger]:
        return list(self.by_key.values())

    def get(self, key: str) -> Trigger | None:
        return self.by_key.get(key)

    def save(self, trigger: Trigger) -> None:
        self.by_key[trigger.key] = trigger

    def delete(self, key: str) -> bool:
        return self.by_key.pop(key, None) is not None

    def add_missing(self, triggers: list[Trigger]) -> list[str]:
        return []


class Notifier:
    def __init__(self) -> None:
        self.sent: list[NotificationRequest] = []

    def submit(self, request: NotificationRequest) -> None:
        self.sent.append(request)


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


class Beeper:
    is_sounding = False

    def __init__(self) -> None:
        self.started = 0

    def start(self) -> None:
        self.started += 1
        self.is_sounding = True

    def stop(self) -> None:
        self.is_sounding = False


def local(y: int, m: int, d: int, h: int, minute: int = 0) -> datetime:
    return datetime(y, m, d, h, minute, tzinfo=KOLKATA).astimezone(UTC)


def rig(now: datetime) -> tuple[AlarmService, Triggers, Notifier, Clock, list[tuple[str, dict]]]:
    repo, notifier, clock = Triggers(), Notifier(), Clock(now)
    heard: list[tuple[str, dict[str, Any]]] = []
    service = AlarmService(repo, KOLKATA, clock, announce=lambda e, d: heard.append((e, d)))
    return service, repo, notifier, clock, heard


def scheduler(repo: Triggers, notifier: Notifier, heard: list, waking: Waking | None = None):
    return Scheduler(repo, notifier, KOLKATA, waking, announce=lambda e, d: heard.append((e, d)))


ONCE = {
    "title": "Review GHUMR campaign",
    "schedule": "once",
    "date": "2026-11-29",
    "time": "11:00",
    "channel": "telegram",
}


class TestOneTime:
    def test_tomorrow_at_eleven_is_listed_with_its_next_run_and_fires_once(self) -> None:
        now = local(2026, 11, 28, 20, 0)
        service, repo, notifier, clock, heard = rig(now)
        made = service.create(ONCE)

        view = service.view(made)
        assert view["next_due_at"] == "2026-11-29T05:30:00Z"  # 11:00 in Kolkata
        assert view["next_local"] == "Sun 29 Nov, 11:00"
        assert view["describe"] == "once on 29 Nov 2026 at 11:00"
        assert view["state"] == "scheduled"

        ticker = scheduler(repo, notifier, heard)
        clock.at = local(2026, 11, 29, 10, 59)
        assert ticker.tick(clock.at) == 0
        clock.at = local(
            2026,
            11,
            29,
            11,
            0,
        )
        assert ticker.tick(clock.at) == 1
        assert [r.title for r in notifier.sent] == ["Review GHUMR campaign"]
        # Nothing is due afterwards, however often the tick runs.
        assert ticker.tick(local(2026, 11, 29, 11, 1)) == 0
        assert ticker.tick(local(2026, 11, 30, 11, 0)) == 0
        assert service.view(repo.by_key[made.key])["state"] == "ringing"
        assert [e for e, _ in heard].count("alarm.fired") == 1

    def test_a_time_that_has_passed_is_refused_inline(self) -> None:
        service, *_ = rig(local(2026, 11, 29, 12, 0))
        with pytest.raises(AlarmError, match="already passed"):
            service.create(ONCE)

    def test_an_alarm_needs_a_title_and_a_real_time(self) -> None:
        service, *_ = rig(local(2026, 11, 28, 20, 0))
        with pytest.raises(AlarmError, match="title"):
            service.create({**ONCE, "title": " "})
        with pytest.raises(AlarmError, match="hours and minutes"):
            service.create({**ONCE, "time": "eleven"})


class TestMonthly:
    def test_day_one_lands_on_the_first(self) -> None:
        rule = Recurrence(at=time(9, 0), month_day=1)
        found = following(local(2026, 11, 28, 20, 0), rule, KOLKATA)
        assert found == local(2026, 12, 1, 9, 0)

    def test_day_thirty_one_falls_on_the_last_day_of_a_shorter_month(self) -> None:
        rule = Recurrence(at=time(9, 0), month_day=31)
        assert following(local(2026, 4, 2, 0, 0), rule, KOLKATA) == local(2026, 4, 30, 9, 0)
        assert following(local(2026, 1, 31, 10, 0), rule, KOLKATA) == local(2026, 2, 28, 9, 0)
        assert following(local(2028, 1, 31, 10, 0), rule, KOLKATA) == local(2028, 2, 29, 9, 0)

    def test_the_year_rolls_over(self) -> None:
        rule = Recurrence(at=time(9, 0), month_day=15)
        assert following(local(2026, 12, 20, 0, 0), rule, KOLKATA) == local(2027, 1, 15, 9, 0)

    def test_the_form_builds_it(self) -> None:
        service, *_ = rig(local(2026, 11, 28, 20, 0))
        made = service.create(
            {"title": "Pay rent", "schedule": "monthly", "month_day": 31, "time": "09:00"}
        )
        assert made.recurrence.month_day == 31
        assert service.view(made)["schedule"]["type"] == "monthly"
        with pytest.raises(AlarmError):
            service.create({"title": "x", "schedule": "monthly", "month_day": 32, "time": "09:00"})


class TestSnooze:
    def test_a_fired_alarm_sounds_again_ten_minutes_later_and_once(self) -> None:
        service, repo, notifier, clock, heard = rig(local(2026, 11, 28, 20, 0))
        made = service.create({**ONCE, "date": "2026-11-28", "time": "21:00"})
        ticker = scheduler(repo, notifier, heard)
        clock.at = local(2026, 11, 28, 21, 0)
        ticker.tick(clock.at)
        assert len(notifier.sent) == 1

        service.snooze(made.key, 10)
        snoozed = repo.by_key[made.key]
        assert snoozed.snooze_until == local(2026, 11, 28, 21, 10)
        assert service.view(snoozed)["state"] == "snoozed"

        ticker.tick(local(2026, 11, 28, 21, 9))
        assert len(notifier.sent) == 1
        assert ticker.tick(local(2026, 11, 28, 21, 10)) == 1
        assert len(notifier.sent) == 2
        assert ticker.tick(local(2026, 11, 28, 21, 11)) == 0
        assert len(notifier.sent) == 2
        assert [e for e, _ in heard].count("alarm.snoozed") == 1

    def test_only_ten_or_thirty_and_only_after_it_has_gone_off(self) -> None:
        service, *_ = rig(local(2026, 11, 28, 20, 0))
        made = service.create(ONCE)
        with pytest.raises(AlarmError, match="not ringing"):
            service.snooze(made.key, 10)
        with pytest.raises(AlarmError, match="10 or 30"):
            service.snooze(made.key, 5)

    def test_acknowledging_answers_the_ringing_alarm_once(self) -> None:
        service, repo, notifier, _clock, heard = rig(local(2026, 11, 28, 20, 0))
        made = service.create({**ONCE, "date": "2026-11-28", "time": "21:00"})
        ticker = scheduler(repo, notifier, heard)
        ticker.tick(local(2026, 11, 28, 21, 0))
        service.acknowledge(made.key)
        assert service.view(repo.by_key[made.key])["state"] == "done"
        with pytest.raises(AlarmError, match="not ringing"):
            service.acknowledge(made.key)
        with pytest.raises(AlarmError, match="not ringing"):
            service.snooze(made.key, 10)

    def test_a_snoozed_alarm_is_not_ringing_until_it_sounds_again(self) -> None:
        service, repo, notifier, _clock, heard = rig(local(2026, 11, 28, 20, 0))
        made = service.create({**ONCE, "date": "2026-11-28", "time": "21:00"})
        ticker = scheduler(repo, notifier, heard)
        ticker.tick(local(2026, 11, 28, 21, 0))
        service.snooze(made.key, 30)
        with pytest.raises(AlarmError, match="not ringing"):
            service.acknowledge(made.key)
        assert ticker.tick(local(2026, 11, 28, 21, 31)) == 1


class TestRestart:
    def test_a_restart_before_the_alarm_keeps_its_time_and_it_still_fires(self) -> None:
        now = local(2026, 11, 28, 20, 0)
        service, repo, notifier, _clock, heard = rig(now)
        made = service.create({**ONCE, "date": "2026-11-28", "time": "20:02"})
        due = repo.by_key[made.key].next_due_at

        revived = scheduler(repo, notifier, heard)  # a fresh process over the same rows
        revived.prepare(local(2026, 11, 28, 20, 1))
        assert repo.by_key[made.key].next_due_at == due
        assert revived.tick(local(2026, 11, 28, 20, 2)) == 1
        assert len(notifier.sent) == 1

    def test_missed_while_down_follows_the_catch_up_rule_and_is_not_repeated(self) -> None:
        now = local(2026, 11, 28, 20, 0)
        service, repo, notifier, _clock, heard = rig(now)
        made = service.create({**ONCE, "date": "2026-11-28", "time": "20:30"})
        ticker = scheduler(repo, notifier, heard)
        back = local(2026, 11, 28, 22, 0)
        missed = ticker.catch_up(back)
        assert [m.key for m in missed] == [made.key]
        assert notifier.sent[0].late is True  # important by default: re-raised, marked late
        assert ticker.tick(back + timedelta(minutes=1)) == 0
        assert len(notifier.sent) == 1


class TestChannels:
    def test_in_app_only_raises_the_event(self) -> None:
        service, repo, notifier, _clock, heard = rig(local(2026, 11, 28, 20, 0))
        made = service.create({**ONCE, "channel": "in-app", "date": "2026-11-28", "time": "21:00"})
        scheduler(repo, notifier, heard).tick(local(2026, 11, 28, 21, 0))
        assert notifier.sent == []
        fired = [d for e, d in heard if e == "alarm.fired"]
        assert fired and fired[0]["key"] == made.key and fired[0]["channel"] == "in-app"

    def test_beep_sounds_the_desktop_alarm_without_a_message(self) -> None:
        service, repo, notifier, clock, heard = rig(local(2026, 11, 28, 20, 0))
        service.create({**ONCE, "channel": "beep", "date": "2026-11-28", "time": "21:00"})
        beeper = Beeper()
        waking = Waking(notifier=notifier, alarm=beeper, now=clock)
        scheduler(repo, notifier, heard, waking).tick(local(2026, 11, 28, 21, 0))
        assert beeper.started == 1
        assert notifier.sent == []

    def test_a_critical_telegram_alarm_still_escalates(self) -> None:
        service, repo, notifier, clock, heard = rig(local(2026, 11, 28, 20, 0))
        made = service.create({**ONCE, "critical": True, "date": "2026-11-28", "time": "21:00"})
        assert made.notification_class is NotificationClass.CRITICAL
        waking = Waking(notifier=notifier, alarm=Beeper(), now=clock)
        scheduler(repo, notifier, heard, waking).tick(local(2026, 11, 28, 21, 0))
        assert waking.active is not None
        assert notifier.sent == []  # the escalation sends its own first message on its own tick


class TestEditing:
    def test_a_seeded_routine_alarm_is_editable_and_cannot_be_deleted(self) -> None:
        service, repo, *_ = rig(local(2026, 11, 28, 20, 0))
        repo.save(
            Trigger(
                key="wake",
                title="Morning",
                body="Up.",
                recurrence=Recurrence(at=time(6, 0), days=EVERY_DAY),
                notification_class=NotificationClass.CRITICAL,
            )
        )
        changed = service.update(
            "wake",
            {"title": "Morning", "schedule": "daily", "time": "06:30", "critical": True},
        )
        assert changed.recurrence.at == time(6, 30)
        assert changed.notification_class is NotificationClass.CRITICAL
        with pytest.raises(AlarmError, match="starting routine"):
            service.delete("wake")

    def test_turning_one_back_on_does_not_owe_what_came_due_while_it_was_off(self) -> None:
        service, _repo, *_ = rig(local(2026, 11, 28, 20, 0))
        made = service.create({"title": "Gym", "schedule": "daily", "time": "07:00"})
        service.set_enabled(made.key, False)
        again = service.set_enabled(made.key, True)
        assert again.next_due_at == local(2026, 11, 29, 7, 0)

    def test_delete_removes_a_made_alarm(self) -> None:
        service, repo, *_ = rig(local(2026, 11, 28, 20, 0))
        made = service.create(ONCE)
        service.delete(made.key)
        assert repo.get(made.key) is None
        with pytest.raises(LookupError):
            service.delete(made.key)

    def test_a_briefing_kind_is_kept(self) -> None:
        service, *_ = rig(local(2026, 11, 28, 20, 0))
        made = service.create(
            {"title": "Brief", "schedule": "weekdays", "time": "08:00", "kind": "briefing"}
        )
        assert made.kind is Kind.BRIEFING
        assert made.channel is Channel.TELEGRAM


def api(now: datetime) -> tuple[TestClient, Triggers]:
    repo = Triggers()
    runtime = SimpleNamespace(
        triggers=repo,
        zone=KOLKATA,
        waking=None,
        bus=None,
        settings=SimpleNamespace(server=SimpleNamespace(port=8765)),
    )
    app = FastAPI()
    register_alarms_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765"), repo


class TestHttp:
    def test_create_list_snooze_ack_and_delete(self) -> None:
        c, _repo = api(datetime.now(UTC))
        tomorrow = (datetime.now(KOLKATA) + timedelta(days=2)).date().isoformat()
        made = c.post("/api/alarms", json={**ONCE, "date": tomorrow}, headers=SAME)
        assert made.status_code == 200 and made.json()["ok"] is True

        body = c.get("/api/alarms").json()
        assert body["zone"] == "Asia/Kolkata"
        assert body["snooze_minutes"] == [10, 30]
        assert [a["title"] for a in body["alarms"]] == ["Review GHUMR campaign"]
        key = body["alarms"][0]["key"]

        assert (
            c.post(f"/api/alarms/{key}/snooze", json={"minutes": 10}, headers=SAME).status_code
            == 400
        )
        edited = c.post(
            f"/api/alarms/{key}", json={**ONCE, "date": tomorrow, "time": "12:15"}, headers=SAME
        )
        assert edited.status_code == 200
        assert c.get("/api/alarms").json()["alarms"][0]["schedule"]["time"] == "12:15"
        off = c.post(f"/api/alarms/{key}/enabled", json={"enabled": False}, headers=SAME)
        assert off.json()["ok"] is True
        assert c.get("/api/alarms").json()["alarms"][0]["state"] == "off"
        assert (
            c.post(f"/api/alarms/{key}/acknowledge", headers=SAME).status_code == 400
        )  # nothing is ringing
        assert c.delete(f"/api/alarms/{key}", headers=SAME).status_code == 200
        assert c.get("/api/alarms").json()["alarms"] == []
        assert c.delete(f"/api/alarms/{key}", headers=SAME).status_code == 404

    def test_a_past_time_comes_back_as_a_sentence(self) -> None:
        c, _ = api(datetime.now(UTC))
        refused = c.post(
            "/api/alarms", json={**ONCE, "date": date(2020, 1, 1).isoformat()}, headers=SAME
        )
        assert refused.status_code == 400
        assert "already passed" in refused.json()["message"]

    def test_a_change_from_another_origin_is_refused(self) -> None:
        c, _ = api(datetime.now(UTC))
        assert (
            c.post("/api/alarms", json=ONCE, headers={"Origin": "http://evil.example"}).status_code
            == 403
        )
        assert c.post("/api/alarms", json=ONCE).status_code == 403
