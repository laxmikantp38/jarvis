"""The encrypted profiles: sealed, locked rather than replaced, and really gone when deleted."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from aos.adapters.identity import store as module
from aos.adapters.identity.store import EncryptedStore
from aos.app.maintenance.backup import BackupService
from aos.domain.identity.people import IdentityRefused, People
from aos.ports.identity import StoreLocked
from tests.unit.identity_support import (
    NOW,
    RAVI,
    MemorySecrets,
    engine_in,
    person,
    store_in,
)

KEY = "identity_key_dev"


def filled(tmp_path: Path) -> tuple[EncryptedStore, MemorySecrets]:
    keys = MemorySecrets()
    store = store_in(tmp_path, keys)
    store.change(lambda people: people.put(person()).put(person("Ravi", RAVI)))
    return store, keys


def test_nothing_exists_before_the_first_enrolment(tmp_path: Path) -> None:
    keys = MemorySecrets()
    store = store_in(tmp_path, keys)
    assert store.read() == People() and not store.exists()
    assert keys.kept == {} and list(tmp_path.iterdir()) == []


def test_a_round_trip_and_nothing_readable_on_disk(tmp_path: Path) -> None:
    store, keys = filled(tmp_path)
    assert {p.name for p in store_in(tmp_path, keys).read().profiles} == {"Asha", "Ravi"}
    sealed = store.path.read_bytes()
    for word in (b"Asha", b"Ravi", b"owner", b"vector", b"consent"):
        assert word not in sealed
    assert [p.name for p in store.path.parent.iterdir()] == ["identity.enc"]
    assert not any(value.split(":")[1].encode() in sealed for value in keys.kept.values())


def test_every_write_has_a_fresh_nonce(tmp_path: Path) -> None:
    store, _keys = filled(tmp_path)
    seen = set()
    for _ in range(20):
        store.change(lambda people: people)
        seen.add(store.path.read_bytes()[len(module.MAGIC) + module.KID_BYTES : module.HEADER])
    assert len(seen) == 20


@pytest.mark.parametrize("place", [0, 8, 16, 30, -1])
def test_a_changed_file_is_locked_and_left_alone(tmp_path: Path, place: int) -> None:
    store, _keys = filled(tmp_path)
    broken = bytearray(store.path.read_bytes())
    broken[place] ^= 1
    store.path.write_bytes(broken)
    with pytest.raises(StoreLocked, match="locked"):
        store.read()
    with pytest.raises(StoreLocked):
        store.change(lambda people: people.put(person("New")))
    assert store.path.read_bytes() == bytes(broken)


@pytest.mark.parametrize("cut", [0, 3, 20, 60])
def test_a_shortened_file_is_locked(tmp_path: Path, cut: int) -> None:
    store, _keys = filled(tmp_path)
    store.path.write_bytes(store.path.read_bytes()[:cut])
    with pytest.raises(StoreLocked):
        store.read()


def test_a_missing_or_wrong_key_locks_and_never_starts_a_new_store(tmp_path: Path) -> None:
    store, keys = filled(tmp_path)
    before, kept = store.path.read_bytes(), keys.kept[KEY]
    for wrong in (None, "", "junk", kept.split(":")[0] + ":" + "00" * 32, "ab:" + "00" * 32):
        keys.kept.pop(KEY, None)
        if wrong is not None:
            keys.kept[KEY] = wrong
        with pytest.raises(StoreLocked, match="locked"):
            store.read()
        with pytest.raises(StoreLocked):
            store.change(lambda people: people.put(person("New")), erase=True)
        assert store.path.read_bytes() == before
        assert keys.kept.get(KEY) == wrong
    keys.kept[KEY] = kept
    assert len(store.read().profiles) == 2


def test_another_environments_file_does_not_open(tmp_path: Path) -> None:
    store, keys = filled(tmp_path)
    live = EncryptedStore(tmp_path / "live", "live", keys)
    live.path.parent.mkdir()
    live.path.write_bytes(store.path.read_bytes())
    keys.kept["identity_key_live"] = keys.kept[KEY]
    with pytest.raises(StoreLocked):
        live.read()


def test_a_crash_during_the_write_keeps_the_old_profiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, keys = filled(tmp_path)
    before = store.path.read_bytes()

    class PowerCut(BaseException): ...

    def cut(_self: EncryptedStore, _part: Path) -> None:
        raise PowerCut

    for erase in (False, True):
        with monkeypatch.context() as patched:
            patched.setattr(EncryptedStore, "_swap", cut)
            with pytest.raises(PowerCut):
                store.change(lambda people: people.drop("asha", NOW), erase=erase)
        assert store.path.read_bytes() == before
        assert len(store_in(tmp_path, keys).read().profiles) == 2
        assert keys.kept[KEY].count(":") == 1  # the half-made change of key was tidied up
    (store.path.parent / "identity.enc.dead.part").write_bytes(b"left by a crash")
    store.change(lambda people: people)
    assert [p.name for p in store.path.parent.iterdir()] == ["identity.enc"]


def test_a_full_disk_is_said_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, _keys = filled(tmp_path)

    def full(_descriptor: int) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(module.os, "fsync", full)
    with pytest.raises(StoreLocked, match="could not be saved"):
        store.change(lambda people: people.drop("asha", NOW), erase=True)
    assert len(store.read().profiles) == 2


def test_writes_at_the_same_time_lose_nothing(tmp_path: Path) -> None:
    keys = MemorySecrets()
    failures: list[BaseException] = []

    def add(number: int) -> None:
        try:
            name = f"p{number}"
            store_in(tmp_path, keys).change(lambda people: people.put(person(name)))
        except BaseException as failure:
            failures.append(failure)

    threads = [threading.Thread(target=add, args=(n,)) for n in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failures == []
    people = store_in(tmp_path, keys).read()
    assert len(people.profiles) == 12 and people.revision == 12


def test_a_change_by_another_program_is_not_overwritten(tmp_path: Path) -> None:
    store, _keys = filled(tmp_path)

    def edit(people: People) -> People:
        store.path.write_bytes(b"somebody else's newer file")
        return people

    with pytest.raises(IdentityRefused, match="changed elsewhere"):
        store.change(edit)
    assert store.path.read_bytes() == b"somebody else's newer file"


def test_no_file_is_written_when_the_key_cannot_be_kept(tmp_path: Path) -> None:
    keys = MemorySecrets()
    keys.fail_after = 0
    store = store_in(tmp_path, keys)
    with pytest.raises(StoreLocked, match="Nothing was saved"):
        store.change(lambda people: people.put(person()))
    assert not store.exists()


def test_deleting_makes_every_older_copy_unreadable(tmp_path: Path) -> None:
    keys = MemorySecrets()
    engine = engine_in(tmp_path, keys)
    engine.store.change(lambda people: people.put(person()).put(person("Ravi", RAVI)))
    path = tmp_path / "identity" / "identity.enc"
    old_copy, old_key = path.read_bytes(), keys.kept[KEY]
    engine.delete("asha")

    left = engine.people()
    assert [p.name for p in left.profiles] == ["Ravi"]
    assert [(d.at, d.what) for d in left.deletions] == [(NOW, "profile")]
    assert old_key.split(":")[1] not in keys.kept[KEY]
    path.write_bytes(old_copy)  # an old backup put back
    with pytest.raises(StoreLocked):
        engine.people()


def test_an_old_key_that_stays_is_said_and_removed_at_the_next_read(tmp_path: Path) -> None:
    store, keys = filled(tmp_path)
    old = keys.kept[KEY].split(":")[1]
    keys.fail_after = 1
    with pytest.raises(StoreLocked, match="old key could not be removed"):
        store.change(lambda people: people.drop("asha", NOW), erase=True)
    assert old in keys.kept[KEY]
    keys.fail_after = None
    assert [p.name for p in store.read().profiles] == ["Ravi"]
    assert old not in keys.kept[KEY]


def test_delete_all_works_on_a_locked_store(tmp_path: Path) -> None:
    keys = MemorySecrets()
    engine = engine_in(tmp_path, keys)
    engine.store.change(lambda people: people.put(person()))
    keys.kept.clear()
    with pytest.raises(StoreLocked):
        engine.people()
    engine.delete_all()
    left = engine.people()
    assert left.profiles == () and [d.what for d in left.deletions] == ["everyone"]


def test_the_key_never_reaches_a_log(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    _store, keys = filled(tmp_path)
    assert keys.history
    assert not any(entry.split(":")[1] in caplog.text for entry in keys.history)


def test_the_file_is_never_put_in_the_backup_copy(tmp_path: Path) -> None:
    store, _keys = filled(tmp_path)
    config = tmp_path / "config.toml"
    config.write_text("x = 1", encoding="utf-8")
    backups = BackupService(tmp_path / "aos.db", tmp_path / "backups", 30, lambda: NOW)
    backups.create()
    backups.copy_off_disk(tmp_path / "synced", 14, (config, store.path))
    copied = {p.name for p in (tmp_path / "synced").iterdir()}
    assert copied == {"aos-2026-12-27.db", "config.toml"}
    assert [p.name for p in (tmp_path / "backups").iterdir()] == ["aos-2026-12-27.db"]
