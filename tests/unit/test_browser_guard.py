"""What the browser may reach, type and click: the pure rules."""

from __future__ import annotations

import ipaddress
from types import SimpleNamespace

import pytest

from aos.app.execution.browser_guard import (
    AddressGuard,
    Refused,
    Unresolved,
    clean_error,
    is_public,
    sensitive_field,
    url_for_log,
)
from aos.app.execution.catalogue import build_registry
from aos.app.execution.desktop_match import is_risky_click
from aos.app.execution.media_pick import Result, ranked, results_from, unmet
from aos.app.execution.screen_specs import ACTING
from aos.app.team.evaluation import EVAL_BLOCKED
from aos.app.team.jobspec import observes
from aos.domain.execution.permission import Level

PUBLIC = "93.184.216.34"


def guard(*addresses: str) -> AddressGuard:
    return AddressGuard(resolve=lambda _host, _port: list(addresses or (PUBLIC,)))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8420/approvals",
        "http://127.8.9.1/",
        "http://0.0.0.0:8420/",
        "http://[::1]:8420/",
        "http://10.0.0.5/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
        "http://100.64.0.1/",
        "http://100.127.255.254/",
        "http://[fd7a:115c:a1e0::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:192.168.0.1]/",
        "http://[2002:7f00:1::]/",
        "http://[64:ff9b::7f00:1]/",
        "http://224.0.0.1/",
        "http://localhost:8420/",
        "http://api.localhost/",
        "http://printer.local/",
        "http://box.tail1234.ts.net/",
    ],
)
def test_private_and_local_addresses_are_refused(url: str) -> None:
    with pytest.raises(Refused):
        guard().check_url(url)


@pytest.mark.parametrize(
    "url",
    ["file:///C:/x", "ftp://example.com/", "javascript:alert(1)", "data:text/html,x",
     "chrome://settings", "mailto:a@b.com", "ms-settings:", "http://", "http://a:999999/"],
)  # fmt: skip
def test_only_http_and_https(url: str) -> None:
    with pytest.raises(Refused):
        guard().check_url(url)


def test_a_name_is_judged_by_where_it_points_and_fails_closed() -> None:
    guard().check_url("https://example.com/a?b=1")
    guard("93.184.216.34", "2606:2800:220:1::1").check_url("https://example.com/")
    for bad in (("127.0.0.1",), (PUBLIC, "192.168.0.9"), ("100.100.1.1",), ("nonsense",)):
        with pytest.raises(Refused):
            guard(*bad).check_url("https://example.com/")

    def broken(_host: str, _port: int) -> list[str]:
        raise OSError("no DNS")

    with pytest.raises(Unresolved, match="could not be looked up"):
        AddressGuard(resolve=broken).check_url("https://example.com/")
    with pytest.raises(Refused):
        AddressGuard(resolve=lambda *_: []).check_url("https://example.com/")


def test_the_only_exception_is_the_injected_one() -> None:
    allowed = AddressGuard(exceptions=frozenset({("127.0.0.1", 5005)}))
    allowed.check_url("http://127.0.0.1:5005/x")
    with pytest.raises(Refused):
        allowed.check_url("http://127.0.0.1:8420/x")
    assert not AddressGuard().exceptions


def test_urls_and_errors_are_written_without_queries() -> None:
    assert url_for_log("https://me:pw@site.com/a?token=abc#x") == "https://site.com/a"
    assert url_for_log("https://www.youtube.com/watch?v=abc123&pp=zz") == (
        "https://www.youtube.com/watch?v=abc123"
    )
    assert url_for_log("site.com/a?token=abc") == "site.com/a"
    said = clean_error("boom at https://s.com/p?k=1\n  call log: fill('hunter2')", ("hunter2",))
    assert said == "boom at https://s.com/p"
    assert "hunter2" not in clean_error("fill hunter2 failed", ("hunter2",))


@pytest.mark.parametrize(
    ("asked", "facts"),
    [
        ("Password", {}),
        ("Secret word", {"type": "password"}),
        ("Code", {"autocomplete": "one-time-code"}),
        ("Number", {"autocomplete": "section-a billing cc-number"}),
        ("Enter OTP", {}),
        ("x", {"name": "card_number"}),
        ("x", {"id": "cardCvv"}),
        ("CVV", {}),
        ("x", {"placeholder": "Account number"}),
        ("IFSC code", {}),
        ("x", {"label": "UPI PIN"}),
        ("x", {"aria": "Verification code"}),
    ],
)
def test_secret_fields_are_known(asked: str, facts: dict[str, str]) -> None:
    assert sensitive_field(asked, facts)


@pytest.mark.parametrize("asked", ["Search", "Email", "Full name", "PIN code", "City", "Message"])
def test_ordinary_fields_are_not(asked: str) -> None:
    assert not sensitive_field(asked, {"type": "text"})


@pytest.mark.parametrize(
    "name",
    ["Send", "Pay now", "Buy", "Sign in", "Sign-up", "Log in", "Subscribe", "Follow", "Post",
     "Publish", "Accept terms", "Accept the terms", "I agree", "Install", "Download",
     "Transfer", "Check out", "Submit", "Delete", "Sub\u200bscribe"],
)  # fmt: skip
def test_risky_names_need_approval(name: str) -> None:
    assert is_risky_click({"name": name})
    spec = build_registry().get("browser.click")
    assert spec.level_for({"name": name}) is Level.APPROVAL


def test_levels_and_marks() -> None:
    registry = build_registry()
    for name in ("open", "search", "read", "tabs", "go", "scroll", "close"):
        assert registry.get(f"browser.{name}").level is Level.OBSERVE, name
    for name in ("media.play", "media.control", "files.find", "files.large"):
        assert registry.get(name).level is Level.OBSERVE, name
    assert registry.get("browser.fill").level is Level.SAFE
    assert registry.get("browser.click").level_for({"name": "Videos"}) is Level.SAFE
    for name in ("browser.read", "browser.click", "media.play", "files.find"):
        assert registry.get(name).reads_untrusted_content, name
    assert registry.shown("browser.fill", {"field": "Name", "text": "secret"}) == {
        "field": "Name",
        "text": "(not logged)",
    }
    assert registry.shown("not-yours:browser.open", {"url": "https://a.com/?t=1"}) == {
        "url": "https://a.com/"
    }
    assert set(ACTING) <= EVAL_BLOCKED
    assert not observes(registry.get("media.play"))
    assert observes(registry.get("browser.read")) and observes(registry.get("files.find"))


def test_picking_skips_adverts_and_respects_year_and_language() -> None:
    rows = [
        {"video": "advert00001", "title": "Buy a phone", "ad": "yes"},
        {"video": "bad id!", "title": "x"},
        {"video": "old00000001", "title": "Hindi hits of 1995"},
        {"video": "want0000001", "title": "Bollywood Songs 2011 Jukebox", "channel": "T"},
        {"video": "want0000001", "title": "again"},
        "junk",
    ]
    found = results_from(rows)
    assert [r.video for r in found] == ["old00000001", "want0000001"]
    assert ranked(found, "Bollywood songs 2011")[0].video == "want0000001"
    assert unmet(found[0], "songs 2011") and not unmet(found[1], "songs 2011")
    english = [Result("aaaaaa", "Romantic songs"), Result("bbbbbb", "Romantic Hindi songs")]
    assert ranked(english, "romantic Hindi songs")[0].video == "bbbbbb"
    assert ranked(english, "romantic songs")[0].video == "aaaaaa"


@pytest.mark.parametrize("text", ["fec0::1", "feff::1"])
def test_the_old_site_local_range_is_private(text: str) -> None:
    assert not is_public(ipaddress.ip_address(text))


def test_this_computers_own_public_addresses_and_home_network_are_off_limits() -> None:
    own = (ipaddress.ip_network("2001:4860:1:2::/64"), ipaddress.ip_network("8.8.4.4/32"))
    guard = AddressGuard(resolve=lambda _h, _p: ["8.8.4.4"], own=lambda: own)
    for host in ("2001:4860:1:2::9", "8.8.4.4", "::ffff:8.8.4.4", "2002:808:404::1", "my.example"):
        with pytest.raises(Refused, match="own network"):
            guard.check_host(host, 443)
    assert guard.check_host("8.8.8.8", 443) and guard.check_host("2001:4860:1:3::9", 443)


def test_the_real_addresses_are_read_and_only_public_ones_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from aos.adapters.browser import own_networks as own

    def cards() -> dict[str, list[SimpleNamespace]]:
        given = ("192.168.1.5", "127.0.0.1", "8.8.4.4", "fe80::1%eth0", "2001:4860:1:2::7",
                 "AA-BB-CC-DD-EE-FF")  # fmt: skip
        return {"eth0": [SimpleNamespace(address=a) for a in given]}

    monkeypatch.setattr(own.psutil, "net_if_addrs", cards)
    monkeypatch.setattr(own, "_kept", [])
    assert {str(n) for n in own.own_networks()} == {"8.8.4.4/32", "2001:4860:1:2::/64"}


def test_the_wired_browser_uses_them(monkeypatch: pytest.MonkeyPatch) -> None:
    from aos.adapters.browser.own_networks import own_networks
    from aos.adapters.system.settings import Settings
    from aos.entrypoints.service.browser_wiring import screen_tools

    tools = screen_tools(Settings(), ())
    assert tools["browser.open"].guard.own is own_networks  # type: ignore[attr-defined]
