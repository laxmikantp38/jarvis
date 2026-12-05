"""One inbound update is handled once, even when it arrives twice or after a restart."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aos.adapters.persistence.sqlite.inbound_repository import SqliteInboundRepository
from aos.adapters.persistence.sqlite.models import Base
from aos.adapters.system.settings import Settings
from aos.entrypoints.service.host import ServiceHost
from aos.ports.channel import InboundMessage

NOW = datetime(2026, 12, 5, 8, 0, tzinfo=UTC)


def repo(path: Path) -> SqliteInboundRepository:
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    return SqliteInboundRepository(sessionmaker(engine))


def test_the_same_update_is_seen_the_second_time_even_after_a_restart(tmp_path: Path) -> None:
    first = repo(tmp_path / "a.db")
    assert first.seen_or_record("telegram", "42", NOW) is False
    assert first.seen_or_record("telegram", "42", NOW) is True
    assert first.seen_or_record("other", "42", NOW) is False
    assert repo(tmp_path / "a.db").seen_or_record("telegram", "42", NOW) is True


def test_old_records_are_pruned(tmp_path: Path) -> None:
    store = repo(tmp_path / "a.db")
    store.seen_or_record("telegram", "1", NOW - timedelta(days=20))
    store.seen_or_record("telegram", "2", NOW)
    assert store.prune(NOW - timedelta(days=14)) == 1
    assert store.seen_or_record("telegram", "1", NOW) is False


def host_for(store: SqliteInboundRepository, handled: list[str]) -> ServiceHost:
    host = ServiceHost(Settings(environment="dev"))
    host._runtime = SimpleNamespace(  # type: ignore[assignment]
        channels=[],
        inbound=store,
        intake=SimpleNamespace(handle=lambda m, reply: handled.append(m.external_id)),
    )
    return host


def message(external_id: str) -> InboundMessage:
    return InboundMessage(
        channel="telegram", external_id=external_id, sender="o", text="hi", received_at=NOW
    )


def test_intake_runs_once_for_a_repeated_update(tmp_path: Path) -> None:
    handled: list[str] = []
    host = host_for(repo(tmp_path / "a.db"), handled)
    host._on_inbound(message("7"))
    host._on_inbound(message("7"))
    assert handled == ["7"]


def test_an_empty_external_id_is_never_deduplicated(tmp_path: Path) -> None:
    handled: list[str] = []
    host = host_for(repo(tmp_path / "a.db"), handled)
    host._on_inbound(message(""))
    host._on_inbound(message(""))
    assert handled == ["", ""]


def test_a_failing_prune_does_not_stop_a_start(tmp_path: Path) -> None:
    host = ServiceHost(Settings(environment="dev"))
    host._runtime = SimpleNamespace(inbound=SimpleNamespace(prune=lambda b: 1 / 0))  # type: ignore[assignment]
    host._prune_inbound()
