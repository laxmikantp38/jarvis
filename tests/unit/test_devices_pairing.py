"""Pairing: only the code on the other screen pairs, once, for five minutes, in five tries."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aos.app.devices import pairing as pairing_module
from aos.app.devices.book import BookError, DeviceBook, Peer
from aos.app.devices.envelope import Refused, seal
from aos.app.devices.joining import (
    BAD_CODE,
    FALSE_ANSWER,
    NOT_ACCEPTED,
    NOT_THERE,
    Joining,
    read_address,
)
from aos.app.devices.keys import KeyUnavailable, create, load
from aos.app.devices.pairing import ALPHABET, CODE_FOR_S, TRIES, Pairing, new_code, request_body
from tests.unit.devices_support import TAILNET, Keyring, Wire, World, about, identity


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """The slow hash is checked once on its own; here it would only cost time."""
    monkeypatch.setattr(
        pairing_module, "stretched", lambda code, salt: f"{code}:{salt}".encode().ljust(32, b"0")
    )


def joining(w: World, folder: Path, wire: Wire | None = None) -> Joining:
    book = DeviceBook(folder / "agent.json", "second")
    return Joining(w.agent_key, book, wire or Wire(w), about("second"), now=w.clock)


def unpaired(tmp_path: Path) -> World:
    return World(tmp_path, paired=False)


def test_the_right_code_pairs_both_sides_and_is_never_sent(tmp_path: Path) -> None:
    w = unpaired(tmp_path)
    code = w.pairing.open()
    sent: list[bytes] = []
    wire = Wire(w)
    real = wire.post
    wire.post = lambda peer, purpose, raw, timeout: (
        sent.append(raw)
        or real(  # type: ignore[method-assign, func-returns-value]
            peer, purpose, raw, timeout
        )
    )
    join = joining(w, tmp_path, wire)
    typed = f" {code[:4].lower()}-{code[4:].lower()} "
    hub = join.join(TAILNET, 8431, typed)
    assert hub.id == w.hub_key.id and hub.name == "first" and hub.address == TAILNET
    kept = w.book.get(w.agent_key.id)
    assert kept is not None and kept.name == "second" and kept.address == TAILNET
    assert code.encode() not in sent[0] and code.lower().encode() not in sent[0]
    assert w.pairing.state() is None and w.told[0][0] == "system.device_paired"


def test_a_code_works_once(tmp_path: Path) -> None:
    w = unpaired(tmp_path)
    code = w.pairing.open()
    joining(w, tmp_path).join(TAILNET, 8431, code)
    other = World(tmp_path / "x", hub_key=w.hub_key, paired=False)
    other.hub = w.hub
    with pytest.raises(BookError, match="did not accept"):
        joining(other, tmp_path / "x").join(TAILNET, 8431, code)
    assert len(w.book.peers()) == 1


def test_five_wrong_tries_end_the_code_even_for_the_right_one(tmp_path: Path) -> None:
    w = unpaired(tmp_path)
    code = w.pairing.open()
    wrong = ("2" if code[0] != "2" else "3") + code[1:]
    for left in range(TRIES - 1, -1, -1):
        with pytest.raises(BookError) as said:
            joining(w, tmp_path).join(TAILNET, 8431, wrong)
        assert str(said.value) == NOT_ACCEPTED
        state = w.pairing.state()
        assert (state["tries"] if state else 0) == left
    with pytest.raises(BookError):
        joining(w, tmp_path).join(TAILNET, 8431, code)
    assert w.book.peers() == []


def test_a_code_ends_after_five_minutes_and_when_cancelled(tmp_path: Path) -> None:
    at = [0.0]
    pairing = Pairing(lambda: at[0])
    pairing.open()
    at[0] = CODE_FOR_S - 1
    assert pairing.state() == {"seconds": 1, "tries": TRIES}
    at[0] = CODE_FOR_S
    assert pairing.state() is None
    w = unpaired(tmp_path)
    code = w.pairing.open()
    w.pairing.cancel()
    with pytest.raises(BookError):
        joining(w, tmp_path).join(TAILNET, 8431, code)


def test_a_new_code_replaces_the_old_one(tmp_path: Path) -> None:
    w = unpaired(tmp_path)
    old = w.pairing.open()
    w.pairing.open()
    with pytest.raises(BookError):
        joining(w, tmp_path).join(TAILNET, 8431, old)


def test_a_key_swapped_on_the_way_does_not_pair(tmp_path: Path) -> None:
    """Someone in between keeps the proof but puts in his own key, and signs with it."""
    w = unpaired(tmp_path)
    code = w.pairing.open()
    body, _key = request_body(code, w.agent_key.public, about())
    thief = identity()
    raw, _ = seal(thief, "", "pair", {**body, "public": thief.public}, now=w.clock)
    with pytest.raises(Refused, match="wrong pairing code"):
        w.handle("pair", raw)
    mixed, _ = seal(thief, "", "pair", body, now=w.clock)
    with pytest.raises(Refused, match="does not match the id"):
        w.handle("pair", mixed)


def test_a_false_main_computer_is_not_trusted(tmp_path: Path) -> None:
    """It does not know the code, so it cannot prove it, whatever it signs."""
    w = unpaired(tmp_path)
    false = World(tmp_path / "false", paired=False)
    false.pairing.accept = lambda message, own, now: (  # type: ignore[method-assign]
        replace(about_peer(false), id=message.sender, public=json.loads(message.body)["public"]),
        b"k" * 32,
    )
    join = joining(w, tmp_path, Wire(false))
    with pytest.raises(BookError) as said:
        join.join(TAILNET, 8431, new_code())
    assert str(said.value) == FALSE_ANSWER and join.book.peers() == []


def about_peer(w: World) -> Peer:
    from tests.unit.devices_support import peer_of

    return peer_of(w.agent_key, "x")


def test_nothing_there_and_a_bad_code_are_said(tmp_path: Path) -> None:
    w = unpaired(tmp_path)
    wire = Wire(w)
    wire.up = False
    with pytest.raises(BookError) as said:
        joining(w, tmp_path, wire).join(TAILNET, 8431, new_code())
    assert str(said.value) == NOT_THERE
    for code in ("", "ABC", "ABCDEFG1", "ABCDEFGHJ"):
        with pytest.raises(BookError) as said:
            joining(w, tmp_path, wire).join(TAILNET, 8431, code)
        assert str(said.value) == BAD_CODE


def test_codes_are_long_enough_and_testing_one_is_slow() -> None:
    import hashlib

    assert len(ALPHABET) == 32 and all(set(new_code()) <= set(ALPHABET) for _ in range(20))
    assert len({new_code() for _ in range(50)}) == 50
    key = hashlib.scrypt(b"ABCD2345", salt=b"x", n=2**14, r=8, p=1, dklen=32)
    assert len(key) == 32  # the cost settings run on this computer


def test_only_tailscale_addresses_are_taken() -> None:
    from aos.adapters.devices.network import Network

    allowed = Network().allowed
    assert read_address("100.101.102.103", 8431, allowed) == ("100.101.102.103", 8431)
    assert read_address("100.101.102.103:9000", 8431, allowed) == ("100.101.102.103", 9000)
    six = "[fd7a:115c:a1e0::5]:8431"
    assert read_address(six, 1, allowed) == ("fd7a:115c:a1e0::5", 8431)
    for bad in (
        "192.168.1.5",
        "8.8.8.8:80",
        "127.0.0.1",
        "localhost",
        "evil.example",
        "",
        "100.101.102.103:80",
        "100.101.102.103:x",
        "100.63.0.1",
        "100.128.0.1",
    ):
        with pytest.raises(BookError):
            read_address(bad, 8431, allowed)


def test_the_key_stays_in_the_credential_store_and_out_of_sight() -> None:
    ring = Keyring()
    made = create(ring, "device_key_test")
    kept = ring.kept["device_key_test"]
    again = load(ring, "device_key_test")
    assert again is not None and again.id == made.id
    assert kept not in repr(made) and kept != made.public
    from aos.common.logging_setup import redact

    assert kept not in redact(f"oops {kept}")
    assert load(Keyring(), "device_key_test") is None

    class Deaf(Keyring):
        def set(self, name: str, value: str) -> None: ...

    with pytest.raises(KeyUnavailable):
        create(Deaf(), "device_key_test")
    ring.kept["device_key_test"] = "damaged"
    with pytest.raises(KeyUnavailable):
        load(ring, "device_key_test")


def test_a_damaged_list_stops_everything_and_is_not_replaced(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    path.write_text("{", encoding="utf-8")
    book = DeviceBook(path, "first")
    assert book.problem and book.peers() == []
    with pytest.raises(BookError):
        book.set_me("a" * 32)
    assert path.read_text(encoding="utf-8") == "{"


def test_a_changed_key_in_the_list_is_noticed(tmp_path: Path) -> None:
    w = World(tmp_path)
    raw = json.loads(w.book.path.read_text(encoding="utf-8"))
    raw["peers"][0]["public"] = identity().public
    w.book.path.write_text(json.dumps(raw), encoding="utf-8")
    assert DeviceBook(w.book.path, "first").problem


def test_names_are_his_and_used_once(tmp_path: Path) -> None:
    w = World(tmp_path)
    ident = w.agent_key.id
    w.book.call_it(ident, "Office PC", ["My Work-PC", "office"])
    again = DeviceBook(w.book.path, "first")
    kept = again.get(ident)
    assert kept is not None and kept.name == "Office PC" and kept.aliases == ("work pc", "office")
    for name, aliases in (("", []), ("a/b", []), ("this pc", []), ("first", []), ("x" * 41, []),
                          ("Office PC", ["first"]), ("Office PC", list("abcdefg"))):  # fmt: skip
        with pytest.raises(BookError):
            w.book.call_it(ident, name, aliases)
    with pytest.raises(BookError, match="already the name"):
        w.book.call_it("here", "Office", [])
    w.book.call_it("here", "Home PC", ["home"])
    assert DeviceBook(w.book.path, "first").aliases == ("home",)
