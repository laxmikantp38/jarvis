"""Alarm rules that cross the service, the scheduler and the desktop alarm."""

from __future__ import annotations

from datetime import timedelta

import pytest

from aos.app.scheduling.alarms import AlarmError, AlarmService
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import RING_SECONDS, Waking
from aos.domain.scheduling.trigger import Channel, NotificationClass
from tests.unit.test_alarms import (
    KOLKATA,
    ONCE,
    Beeper,
    Clock,
    Notifier,
    Triggers,
    local,
    rig,
)

NOW = local(2026, 11, 28, 20, 0)
SOON = {**ONCE, "date": "2026-11-28", "time": "21:00"}


def wired(critical_first: bool = False):
    """A service and scheduler that share one real Waking and one desktop alarm."""
    repo, notifier, clock, beeper = Triggers(), Notifier(), Clock(NOW), Beeper()
    waking = Waking(notifier=notifier, alarm=beeper, now=clock)
    heard: list = []
    announce = lambda e, d: heard.append((e, d))  # noqa: E731
    service = AlarmService(repo, KOLKATA, clock, waking=waking, announce=announce)
    ticker = Scheduler(repo, notifier, KOLKATA, waking, announce=announce)
    return service, ticker, repo, notifier, clock, beeper, waking


class TestTheBeepOwnsOnlyItsOwnSound:
    def test_it_stops_by_itself_at_the_ring_time_and_not_a_second_before(self) -> None:
        _s, _t, _r, notifier, clock, beeper, waking = wired()
        waking.ring("a")
        assert beeper.is_sounding
        clock.at = NOW + timedelta(seconds=RING_SECONDS - 1)
        waking.tick()
        assert beeper.is_sounding
        clock.at = NOW + timedelta(seconds=RING_SECONDS)
        waking.tick()
        assert not beeper.is_sounding
        assert notifier.sent == []

    def test_a_beep_timeout_does_not_cut_an_escalations_sound(self) -> None:
        service, ticker, repo, _n, clock, beeper, waking = wired()
        critical = service.create({**SOON, "critical": True, "time": "20:01"})
        ticker.tick(local(2026, 11, 28, 20, 1))
        assert waking.active is not None
        beeper.start()  # the escalation's own noise, not a beep
        clock.at = NOW + timedelta(seconds=RING_SECONDS * 3)
        waking.tick()
        assert beeper.is_sounding, "no beep owns this sound, so its timeout cannot stop it"
        assert repo.get(critical.key) is not None

    def test_silence_stops_only_the_alarm_that_owns_the_sound(self) -> None:
        _s, _t, _r, _n, _c, beeper, waking = wired()
        waking.ring("mine")
        assert waking.silence("someone-else") is False
        assert beeper.is_sounding
        assert waking.silence("mine") is True
        assert not beeper.is_sounding


class TestAnsweringOneAlarmLeavesTheOthers:
    def test_snoozing_a_beep_leaves_another_alarms_escalation_running(self) -> None:
        service, ticker, repo, _n, _c, beeper, waking = wired()
        critical = service.create({**SOON, "critical": True, "time": "20:01"})
        beep = service.create({**SOON, "channel": "beep", "time": "20:02"})
        ticker.tick(local(2026, 11, 28, 20, 1))
        ticker.tick(local(2026, 11, 28, 20, 2))
        assert waking.active is not None and not waking.active.acknowledged
        assert beeper.is_sounding

        service.snooze(beep.key, 10)
        assert not beeper.is_sounding
        assert waking.active is not None and not waking.active.acknowledged
        assert repo.get(critical.key).acknowledged_at is None  # type: ignore[union-attr]

    def test_answering_the_critical_alarm_does_not_stop_a_beep(self) -> None:
        service, ticker, _r, _n, _c, beeper, waking = wired()
        critical = service.create({**SOON, "critical": True, "time": "20:01"})
        beep = service.create({**SOON, "channel": "beep", "time": "20:02"})
        ticker.tick(local(2026, 11, 28, 20, 1))
        ticker.tick(local(2026, 11, 28, 20, 2))
        service.acknowledge(critical.key)
        assert waking.active is not None and waking.active.acknowledged
        assert beeper.is_sounding, "the beep belongs to the other alarm"
        service.acknowledge(beep.key)
        assert not beeper.is_sounding

    @pytest.mark.parametrize("channel", ["in-app", "beep"])
    def test_a_critical_alarm_escalates_whatever_its_channel(self, channel: str) -> None:
        service, ticker, _r, _n, _c, _b, waking = wired()
        made = service.create({**SOON, "critical": True, "channel": channel, "time": "20:01"})
        assert made.notification_class is NotificationClass.CRITICAL
        ticker.tick(local(2026, 11, 28, 20, 1))
        assert waking.active is not None


class TestToggleDeleteAndEdit:
    def test_turning_off_and_on_again_drops_a_pending_snooze(self) -> None:
        service, ticker, repo, notifier, clock, _b, _w = wired()
        made = service.create(SOON)
        ticker.tick(local(2026, 11, 28, 21, 0))
        service.snooze(made.key, 10)
        clock.at = local(2026, 11, 28, 21, 5)
        service.set_enabled(made.key, False)
        assert repo.get(made.key).snooze_until is None  # type: ignore[union-attr]
        service.set_enabled(made.key, True)
        assert ticker.tick(local(2026, 11, 28, 21, 11)) == 0
        assert len(notifier.sent) == 1

    def test_disabling_or_deleting_a_ringing_beep_silences_it(self) -> None:
        service, ticker, _r, _n, _c, beeper, _w = wired()
        first = service.create({**SOON, "channel": "beep"})
        ticker.tick(local(2026, 11, 28, 21, 0))
        assert beeper.is_sounding
        service.set_enabled(first.key, False)
        assert not beeper.is_sounding
        second = service.create({**SOON, "channel": "beep", "time": "21:30"})
        ticker.tick(local(2026, 11, 28, 21, 30))
        assert beeper.is_sounding
        service.delete(second.key)
        assert not beeper.is_sounding

    def test_an_edit_keeps_the_alarm_answered(self) -> None:
        service, ticker, repo, _n, _c, _b, _w = wired()
        made = service.create(SOON)
        ticker.tick(local(2026, 11, 28, 21, 0))
        service.acknowledge(made.key)
        service.update(made.key, {**SOON, "title": "Renamed"})
        kept = repo.get(made.key)
        assert kept is not None and kept.acknowledged_at is not None
        assert service.view(kept)["state"] == "done"

    def test_renaming_or_reenabling_a_spent_one_time_alarm_is_allowed(self) -> None:
        service, ticker, repo, _n, _c, _b, _w = wired()
        made = service.create(SOON)
        ticker.tick(local(2026, 11, 28, 21, 0))
        renamed = service.update(made.key, {**SOON, "title": "New name", "channel": "in-app"})
        assert renamed.title == "New name" and renamed.next_due_at is None
        service.set_enabled(made.key, False)
        assert service.set_enabled(made.key, True).enabled is True
        # Moving it to a time that has passed is still refused.
        with pytest.raises(AlarmError, match="already passed"):
            service.update(made.key, {**SOON, "time": "19:00"})
        assert repo.get(made.key).recurrence.at.hour == 21  # type: ignore[union-attr]


class TestInputs:
    def test_flags_are_real_booleans_or_the_words(self) -> None:
        service, *_ = rig(NOW)
        off = service.create({**ONCE, "enabled": "false", "critical": "false"})
        assert off.enabled is False and off.notification_class is not NotificationClass.CRITICAL
        on = service.create({**ONCE, "critical": "True"})
        assert on.notification_class is NotificationClass.CRITICAL
        with pytest.raises(AlarmError, match="critical must be true or false"):
            service.create({**ONCE, "critical": "maybe"})
        with pytest.raises(AlarmError, match="enabled must be true or false"):
            service.create({**ONCE, "enabled": 0})

    @pytest.mark.parametrize("bad", ["06:30+05:30", "06:30Z", "06:30-01:00"])
    def test_a_time_with_an_offset_is_refused_not_trimmed(self, bad: str) -> None:
        service, *_ = rig(NOW)
        with pytest.raises(AlarmError, match="plain local time"):
            service.create({"title": "Gym", "schedule": "daily", "time": bad})

    def test_a_beep_alarm_with_no_desktop_alarm_falls_back_to_a_message(self) -> None:
        service, repo, notifier, _clock, heard = rig(NOW)
        service.create({**SOON, "channel": "beep"})
        Scheduler(repo, notifier, KOLKATA, None, announce=lambda e, d: heard.append((e, d))).tick(
            local(2026, 11, 28, 21, 0)
        )
        assert len(notifier.sent) == 1

    def test_the_http_switch_reads_the_word_false_as_off(self) -> None:
        from tests.unit.test_alarms import SAME, api

        c, _repo = api(NOW)
        key = c.post("/api/alarms", json={**ONCE, "date": "2999-01-01"}, headers=SAME)
        assert key.status_code == 200
        alarm_key = c.get("/api/alarms").json()["alarms"][0]["key"]
        off = c.post(f"/api/alarms/{alarm_key}/enabled", json={"enabled": "false"}, headers=SAME)
        assert off.json()["ok"] is True
        assert c.get("/api/alarms").json()["alarms"][0]["enabled"] is False
        bad = c.post(f"/api/alarms/{alarm_key}/enabled", json={"enabled": "nope"}, headers=SAME)
        assert bad.status_code == 400
        assert Channel.TELEGRAM.value == "telegram"
