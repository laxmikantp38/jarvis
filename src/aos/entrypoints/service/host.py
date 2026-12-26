"""Service lifecycle: wiring and loop, no domain logic.

Starts, announces itself, reports anything it missed, then ticks the scheduler
until stopped. A failure here is surfaced to the user rather than left in a log
nobody opens (FR-97).
"""

from __future__ import annotations

import ctypes
import logging
import os
import signal
import threading
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from aos.adapters.system.file_instance_lock import FileInstanceLock
from aos.adapters.system.settings import Settings
from aos.app.finance.goals import seed_goals
from aos.app.maintenance.backup import BackupService
from aos.app.marketing.destinations import sync_connected
from aos.app.scheduling.routine import default_automations, default_routine
from aos.app.scheduling.scheduler import MissedOccurrence
from aos.app.work.projects import SUPERSEDED, default_projects
from aos.common import paths
from aos.common.logging_setup import configure
from aos.common.timeutil import utc_now
from aos.domain.scheduling.trigger import NotificationClass
from aos.domain.work.social import default_accounts
from aos.entrypoints.api.app import create_app
from aos.entrypoints.api.server import LocalInterface
from aos.entrypoints.service.wiring import Runtime, build
from aos.ports.channel import InboundMessage, OutboundMessage

log = logging.getLogger(__name__)

BACKUP_RETAIN_DAYS = 30
USAGE_RETAIN_DAYS = 90
EVENT_RETAIN_DAYS = 30
INBOUND_RETAIN_DAYS = 14
DOWNTIME_WORTH_REPORTING = timedelta(minutes=5)
CLEAN_STOP_WAIT = 8.0
"""Seconds a windows shutdown handler waits for the clean stop; the system gives about five."""


@dataclass(frozen=True)
class Downtime:
    since: str
    duration: timedelta


def describe(gap: timedelta) -> str:
    hours, seconds = divmod(int(gap.total_seconds()), 3600)
    minutes = seconds // 60
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


class ServiceHost:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._runtime: Runtime | None = None
        self._interface: LocalInterface | None = None
        self._stop = threading.Event()
        self._clean = threading.Event()
        """Set once the clean stop has finished; a shutdown handler waits for it."""
        self._console_handler: object | None = None
        self._usage_pruned = ""
        self._events_pruned = ""

    def run(self) -> int:
        configure(
            level=self._settings.logging.level,
            log_directory=paths.log_dir(self._settings.environment),
            json_file=self._settings.logging.json_file,
            keep_days=self._settings.logging.keep_days,
        )
        # AD-17: nothing that fires or polls starts before the lock is held.
        with FileInstanceLock(paths.lock_file(self._settings.environment)):
            self._runtime = build(self._settings)
            if self._runtime.quit is not None:  # started again: an old quit no longer applies
                self._runtime.quit.clear()
                self._runtime.quit.bind(self._stop.set)
            self._install_signal_handlers()
            self._announce()
            self._report_downtime()
            self._prune_inbound()
            self._prepare_schedule()
            self._start_channels()
            self._start_interface()
            self._start_voice()
            self._start_watching()
            try:
                self._serve()
                try:
                    self._require_runtime().bus.emit("system.stopped", data={"clean": True})
                except Exception:  # a failing log must never leave the stop looking unclean
                    log.warning("could not log the stop", exc_info=True)
                # Before the channels go down, so the goodbye can still be sent. This is what
                # removes the run marker: without it the next start reports a crash.
                self._require_runtime().lifecycle.on_clean_stop()
                self._clean.set()
            finally:
                self._require_runtime().watchdog.stop()
                self._stop_voice()
                self._require_runtime().bus.close()
                self._stop_interface()
                self._stop_channels()
                self._require_runtime().team.shutdown()
        log.info("stopped cleanly")
        return 0

    # --- startup ---------------------------------------------------------

    def _announce(self) -> None:
        runtime = self._require_runtime()
        name = self._settings.agent_name
        local = runtime.clock.now_local().strftime("%a %d %b, %H:%M")
        banner = f"\n  {name} is online.  {local}  ({self._settings.environment})"
        if not self._settings.is_live:
            banner += "\n  dev environment - channels are stubbed, nothing will be sent."
        # Flushed: this is the signal the user looks for, and a hard kill must
        # not swallow it in a buffer.
        print(banner + "\n", flush=True)
        log.info("%s online in %s", name, self._settings.environment)

    def _report_downtime(self) -> None:
        """AD-26 / NFR-20: say what was missed instead of pretending nothing was."""
        runtime = self._require_runtime()
        previous = runtime.heartbeat.last_beat()
        if previous is None:
            return
        gap = utc_now() - previous
        if gap < DOWNTIME_WORTH_REPORTING:
            return
        window = describe(gap)
        print(
            f"  I was not running for {window} (since {previous.isoformat()})."
            "\n  Scheduled nudges only fire while this machine is on.\n",
            flush=True,
        )
        log.warning("downtime detected: %s", window)

    def _prepare_schedule(self) -> None:
        runtime = self._require_runtime()
        new_projects = runtime.projects.add_missing(default_projects(), SUPERSEDED)
        if new_projects:
            print(f"  Tracking: {', '.join(new_projects)}." + chr(10), flush=True)
            log.info("seeded projects: %s", new_projects)

        added = runtime.social_accounts.add_missing(default_accounts())
        sync_connected(runtime.social_accounts, runtime.projects, runtime.studio.publishers)
        social = getattr(runtime, "social_health", None)
        if social is not None:  # a read-only Meta check, off the startup path
            social.check_in_background()
        if added:
            log.info("seeded %d social accounts", added)

        self._seed_goals()

        automations = getattr(runtime, "automations", None)
        if automations is not None:  # the built-in reports, off until he turns them on
            automations.seed(default_automations())
        seeded = runtime.triggers.add_missing(default_routine())
        if seeded:
            print(f"  Set up your routine: {', '.join(seeded)}.\n", flush=True)
            log.info("seeded triggers: %s", seeded)

        now = utc_now()
        runtime.scheduler.prepare(now)
        self._report_missed(runtime.scheduler.catch_up(now))
        self._print_next_due()

    def _report_missed(self, missed: list[MissedOccurrence]) -> None:
        """Say what came due while the machine was off, once and concisely.

        A list beats a pile of individual nudges at breakfast; the ones worth
        acting on have already been re-raised through the notifier.
        """
        if not missed:
            return
        runtime = self._require_runtime()
        reraised = [m for m in missed if m.reraised]
        let_go = [m for m in missed if not m.reraised]

        report = [f"  While I was off, {len(missed)} came due:"]
        for occurrence in sorted(missed, key=lambda m: m.due_at):
            when = occurrence.due_at.astimezone(runtime.zone).strftime("%a %H:%M")
            marker = "resent" if occurrence.reraised else "let go"
            report.append(f"    {when}  {occurrence.title}  ({marker})")
        newline = chr(10)
        print(newline.join(report) + newline, flush=True)

        log.info(
            "missed %d occurrences: %d re-raised, %d discarded",
            len(missed),
            len(reraised),
            len(let_go),
        )

    def _seed_goals(self) -> None:
        """Seed the tree once, then keep it in step with what has arrived."""
        runtime = self._require_runtime()
        goals = runtime.settings.goals
        new_goals = runtime.goals.add_missing(
            seed_goals(goals.target_money, goals.start_date, goals.deadline_date)
        )
        if new_goals:
            log.info("seeded goals: %s", new_goals)
        runtime.goal_engine.sync_root_target(goals.target_money)
        runtime.goal_engine.refresh_from_records()

        standing = runtime.goal_engine.standing()
        if standing is not None and standing.assessment.projects:
            goal = standing.goal
            print(
                f"  Goal:       {goal.describe_value(goal.current)} of "
                f"{goal.describe_value(goal.target_or_zero)} "
                f"- {standing.assessment.verdict.value}" + chr(10),
                flush=True,
            )

    def _print_next_due(self) -> None:
        runtime = self._require_runtime()
        upcoming = sorted(
            (t for t in runtime.triggers.all() if t.enabled and t.next_due_at),
            key=lambda t: t.next_due_at,  # type: ignore[arg-type,return-value]
        )
        if not upcoming:
            return
        nxt = upcoming[0]
        when = nxt.next_due_at.astimezone(runtime.zone)  # type: ignore[union-attr]
        print(f"  Next up: {nxt.title} at {when.strftime('%H:%M on %a')}.\n", flush=True)

    def _start_channels(self) -> None:
        runtime = self._require_runtime()
        for channel in runtime.channels:
            channel.start(self._on_inbound)
        reachable = [c.name for c in runtime.channels if c.reaches_a_real_person]
        if reachable:
            names = ", ".join(reachable)
            print(f"  Listening on {names}." + chr(10), flush=True)
            log.info("channels listening: %s", reachable)

    def _start_interface(self) -> None:
        runtime = self._require_runtime()
        server = runtime.settings.server
        self._interface = LocalInterface(create_app(runtime), host=server.host, port=server.port)
        if self._interface.start():
            print(f"  Interface:  {self._interface.url}" + chr(10), flush=True)
        else:
            # Said out loud rather than logged: a dead interface with a live
            # service looks like the whole thing is broken.
            print(
                f"  Interface could not start on port {server.port} - something else"
                f" is using it. Everything else is running." + chr(10),
                flush=True,
            )

    def _start_voice(self) -> None:
        """The voice listens with the service; a voice that cannot start never stops it."""
        runtime = self._require_runtime()

        def power() -> str:
            return runtime.system.power().state.value

        def publish(state: dict[str, object]) -> None:
            runtime.bus.broadcast("voice.state", dict(state))

        try:
            if runtime.voice_live.start(self._settings, publish, power):
                name = self._settings.agent_name
                print(f"  Voice:      listening for '{name}'." + chr(10), flush=True)
        except Exception:
            log.exception("the voice could not start")

    def _stop_voice(self) -> None:
        try:
            self._require_runtime().voice_live.stop()
        except Exception:
            log.warning("the voice did not stop cleanly", exc_info=True)

    def _stop_interface(self) -> None:
        if self._interface is not None:
            self._interface.stop()

    def _stop_channels(self) -> None:
        runtime = self._require_runtime()
        for channel in runtime.channels:
            channel.stop()

    def _start_watching(self) -> None:
        """Tell the owner it started (and if it is back from a crash), then watch it."""
        runtime = self._require_runtime()
        recovered = runtime.lifecycle.on_start()
        if recovered:
            print(f"  {recovered}" + chr(10), flush=True)
        runtime.watchdog.start()

    def _on_inbound(self, message: InboundMessage) -> None:
        """Every channel converges here; none gets a private route in (AD-6)."""
        runtime = self._require_runtime()
        origin = next((c for c in runtime.channels if c.name == message.channel), None)

        def reply(text: str) -> None:
            if origin is None:
                log.warning("no channel named %s to reply on", message.channel)
                return
            origin.send(
                OutboundMessage(
                    dedupe_key=f"reply:{message.channel}:{message.external_id}",
                    title="",
                    body=text,
                    notification_class=NotificationClass.NORMAL,
                    urgent=True,  # an answer to the owner is never held behind the rate limit
                )
            )

        if message.external_id:
            try:
                if runtime.inbound.seen_or_record(message.channel, message.external_id, utc_now()):
                    log.debug("already handled %s:%s", message.channel, message.external_id)
                    return
            except Exception:  # a failing record must not silence the owner
                log.warning("could not record inbound %s", message.external_id, exc_info=True)
        if message.reply_to_text:  # answering a reminder stops that item's escalation
            runtime.escalation.replied(message.reply_to_text)
        try:
            runtime.intake.handle(message, reply)
        except Exception:
            log.exception("intake failed for %s", message.external_id)
            reply("Something went wrong handling that. It is in the log.")

    # --- loop ------------------------------------------------------------

    def _serve(self) -> None:
        runtime = self._require_runtime()
        log.info("scheduler running; ctrl-c to stop")
        # Work first, then wait (the loop's first piece runs at once), so a check that is
        # already due never sits idle for a full tick. The loop has its own thread so the
        # watchdog can see it stall and start it again if it dies.
        runtime.loop.start(lambda: self._work(runtime))
        while not self._stop.wait(1.0):
            pass
        runtime.watchdog.stop()  # first: it must not restart a loop that is being stopped
        runtime.loop.stop()
        runtime.loop.join(5.0)

    def _work(self, runtime: Runtime) -> None:
        now = utc_now()
        state = runtime.system.state.state
        paused = state.paused
        runtime.scheduler.tick(now)  # holds back its own firings during a pause
        if not paused:
            runtime.footage_watch.run_if_due(now)
        try:
            runtime.autopilot.run_if_due(now)
        except Exception:  # a failed morning run must not stop the scheduler
            log.exception("marketing autopilot failed")
        lead = getattr(runtime, "lead", None)
        if lead is not None and not paused:  # the day's reels: a cheap check, a job only if short
            try:
                lead.catchup.run_if_due(now)
            except Exception:  # never stops the scheduler
                log.exception("reels catch-up failed")
        posts = getattr(runtime, "posts", None)
        if posts is not None and not paused:  # scheduled posts, once a minute; held while off
            posts.schedule.tick(now)
            try:  # an approval he granted whose job is gone is still carried out
                posts.sweep.tick(now)
            except Exception:  # never stops the scheduler
                log.exception("granted publish sweep failed")
            chiku = getattr(posts, "chiku", None)
            if chiku is not None:  # Chiku bridge jobs -> studio assets -> approval card
                chiku.tick(now)
        automations = getattr(runtime, "automations", None)
        if automations is not None:  # holds its own fires while switched off
            try:
                automations.tick(now)
            except Exception:  # one bad automation must not stop the scheduler
                log.exception("automations failed")
        growth = getattr(runtime, "growth", None)
        if growth is not None:  # Kabir's morning and Monday reports; one cheap check per tick
            try:
                growth.run_if_due(now)
            except Exception:  # a failed report must not stop the scheduler
                log.exception("growth reports failed")
        if not (paused and state.pause_alarms):  # a pause that holds alarms silences them too
            runtime.waking.tick()
        if not paused:  # switched off, nothing held for later goes out; turning on releases it
            runtime.notifier.release_due()
            runtime.escalation.tick(now)  # paused while off; carries on from its step on ON
        self._backup_if_due()
        self._prune_usage_if_due(runtime)
        self._prune_events_if_due(runtime)
        runtime.bus.flush_due()
        runtime.heartbeat.beat()

    def _backup_if_due(self) -> None:
        """One database backup per day, named by date, so a restart never doubles it."""
        service = BackupService(
            database=paths.database_file(self._settings.environment),
            directory=paths.backup_dir(self._settings.environment),
            retain_days=BACKUP_RETAIN_DAYS,
            now=utc_now,
        )
        made = (service.directory / f"aos-{utc_now():%Y-%m-%d}.db").exists()
        copy = self._settings.backup.copy_to.strip()
        if made and (not copy or (Path(copy) / f"aos-{utc_now():%Y-%m-%d}.db").exists()):
            return
        try:
            if not made:
                service.create()
                service.prune()
            if copy:
                extras = (paths.config_file(),)
                service.copy_off_disk(Path(copy), self._settings.backup.copy_keep_days, extras)
        except Exception:  # a failed backup is logged, and retried next tick
            log.exception("daily backup failed")

    def _prune_usage_if_due(self, runtime: Runtime) -> None:
        """Drop model usage rows older than 90 days, once a day."""
        today = f"{utc_now():%Y-%m-%d}"
        if self._usage_pruned == today:
            return
        try:
            removed = runtime.usage.prune(USAGE_RETAIN_DAYS)
            self._usage_pruned = today
            if removed:
                log.info("pruned %d old model usage rows", removed)
        except Exception:  # retried on the next tick
            log.exception("pruning model usage failed")

    def _prune_events_if_due(self, runtime: Runtime) -> None:
        """Drop event log rows older than 30 days, once a day."""
        today = f"{utc_now():%Y-%m-%d}"
        if self._events_pruned == today:
            return
        try:
            removed = runtime.bus.prune(EVENT_RETAIN_DAYS)
            self._events_pruned = today
            if removed:
                log.info("pruned %d old events", removed)
        except Exception:  # retried on the next tick
            log.exception("pruning the event log failed")

    def _prune_inbound(self) -> None:
        try:
            removed = self._require_runtime().inbound.prune(
                utc_now() - timedelta(days=INBOUND_RETAIN_DAYS)
            )
            if removed:
                log.info("pruned %d old inbound records", removed)
        except Exception:  # not worth stopping a start
            log.warning("pruning inbound records failed", exc_info=True)

    def _install_signal_handlers(self) -> None:
        def handle(signum: int, _frame: object) -> None:
            log.info("received signal %s, shutting down", signum)
            self._stop.set()

        for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", signal.SIGINT)):
            signal.signal(sig, handle)
        if os.name == "nt":
            self._watch_windows_shutdown()

    def _watch_windows_shutdown(self) -> None:
        """Treat closing the console, logging off and shutting down as a clean stop.

        Windows sends these to a console process as control events, not as signals, and kills
        it a few seconds later. The handler asks the main thread to stop and waits for the stop
        to finish, so an ordinary shutdown of the PC is not reported as a crash next morning.
        """
        close, logoff, shutdown = 2, 5, 6

        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)  # type: ignore[attr-defined,untyped-decorator,unused-ignore]
        def handler(event: int) -> int:
            if event not in {close, logoff, shutdown}:
                return 0  # ctrl-c and ctrl-break stay with Python's own handling
            log.info("windows control event %s, shutting down", event)
            self._stop.set()
            self._clean.wait(CLEAN_STOP_WAIT)
            return 1

        try:
            ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)  # type: ignore[attr-defined,unused-ignore]
            self._console_handler = handler  # kept: a collected callback would crash the process
        except Exception:
            log.warning("could not watch for windows shutdown events", exc_info=True)

    def _require_runtime(self) -> Runtime:
        if self._runtime is None:  # pragma: no cover - programmer error
            msg = "runtime not built"
            raise RuntimeError(msg)
        return self._runtime
