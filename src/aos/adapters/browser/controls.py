"""browser.click and browser.fill, and the page pin a click's approval carries.

A click is judged on what the control really says, not only on what was asked: asking for
"now" must not press "Buy now" without his approval. Fields for passwords, codes, cards and
banks are never typed into, and what is typed is not written down.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from aos.adapters.browser.base import DONE, UNVERIFIED, BrowserTool, address_of, answer, fail
from aos.adapters.browser.page_scripts import BODY_TEXT, ELEMENT_FACTS
from aos.adapters.browser.reading import check_walls
from aos.adapters.browser.session import BrowserSession, NoWindow
from aos.app.execution.browser_guard import sensitive_field, url_for_log
from aos.app.execution.desktop_match import is_risky_click
from aos.ports.execution import ToolResult

_CLICKABLE = ("button", "link", "menuitem", "tab", "checkbox", "radio", "option", "switch")
_FIELDS = ("textbox", "searchbox", "combobox", "spinbutton")
_UNFILLABLE = ("button", "submit", "reset", "checkbox", "radio", "file", "image", "hidden")
_LOOK = 4_000
_MAX_MATCHES = 10


def _visible(found: Any) -> list[Any]:
    matches = [found.nth(i) for i in range(min(found.count(), _MAX_MATCHES))]
    return [m for m in matches if m.is_visible()]


def _said(facts: Mapping[str, str]) -> str:
    return " ".join(facts.get(key, "") for key in ("shown", "aria", "title")).strip()


def _find(page: Any, name: str) -> tuple[list[Any], bool]:
    """(visible controls called `name`, whether by exactly that name)."""
    for exact in (True, False):
        found: list[Any] = []
        for role in _CLICKABLE:
            found += _visible(page.get_by_role(role, name=name, exact=exact))
        found = found or _visible(page.get_by_text(name, exact=exact))
        if found:
            return found, exact
    return [], False


@dataclass(frozen=True)
class ClickTool(BrowserTool):
    name = "browser.click"

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        wanted = inputs.get("name", "").strip()
        if not wanted:
            return fail("no control named", "inputs")
        page = browsing.page
        found, exact = _find(page, wanted)
        if not found:
            return fail(f"nothing called {wanted!r} is visible on the page", "not_found")
        facts = found[0].evaluate(ELEMENT_FACTS)
        if not exact:
            names = list(dict.fromkeys(_said(f.evaluate(ELEMENT_FACTS))[:80] for f in found))
            if len(names) > 1:
                return fail(f"several controls match: {' | '.join(names[:8])}", "ambiguous")
        real = _said(facts)
        if is_risky_click({"name": real[:200]}) and not is_risky_click({"name": wanted}):
            return fail(
                f"that control says {real[:100]!r}, which needs his approval: "
                "ask again with its full name",
                "needs_approval",
            )
        if facts.get("secret_form"):
            return fail(
                "that button would submit a password or card form; he presses it himself",
                "sensitive",
            )
        href = facts.get("href", "")
        if href and not href.lower().startswith(("http:", "https:", "javascript:", "blob:")):
            return fail("that link opens another program, which I do not do", "external_link")
        before = self._look(browsing)
        found[0].click()
        clicked = real[:80] or wanted
        for _ in range(8):
            browsing.page.wait_for_timeout(250)
            if self._look(browsing) != before:
                check_walls(browsing.page)
                return answer(
                    DONE, f"clicked {clicked}", clicked=clicked, url=address_of(browsing.page)
                )
        return answer(UNVERIFIED, clicked=clicked, note="clicked, but nothing visible changed")

    def _look(self, browsing: Any) -> tuple[object, ...]:
        """What a click could change."""
        page, text = browsing.page, ""
        with suppress(Exception):  # mid-navigation there is no body to read
            text = str(page.evaluate(BODY_TEXT, _LOOK))
        return (len(browsing.pages), str(page.url), text)


@dataclass(frozen=True)
class FillTool(BrowserTool):
    name = "browser.fill"

    def secrets(self, inputs: Mapping[str, str]) -> tuple[str, ...]:
        return (inputs.get("text", ""),)

    def run(self, browsing: Any, inputs: Mapping[str, str]) -> ToolResult:
        label, text = inputs.get("field", "").strip(), inputs.get("text", "")
        if not label or not text:
            return fail("give the field's label and the text", "inputs")
        refusal = fail(
            "that field takes a password, code, card or bank detail; he types it himself",
            "sensitive",
        )
        if sensitive_field(label, {}):
            return refusal
        field = self._field(browsing.page, label)
        if field is None:
            return fail(f"no field labelled {label!r} is visible", "not_found")
        facts = field.evaluate(ELEMENT_FACTS)
        if sensitive_field(label, facts):
            return refusal
        tag = facts.get("tag", "")
        editable = tag in ("input", "textarea", "select") or bool(facts.get("editable"))
        if not editable or facts.get("type", "") in _UNFILLABLE:
            return fail(f"{label!r} is not a field that takes text", "not_a_field")
        if tag == "select":
            field.select_option(label=text)
            held = bool(field.input_value())
        else:
            if tag == "input":
                text = " ".join(text.splitlines())  # a new line could submit the form
            field.fill(text)
            read = field.inner_text() if facts.get("editable") else field.input_value()
            held = read.strip() == text.strip()
        if held:
            return answer(DONE, f"filled {label}", field=label, note="nothing was submitted")
        return answer(UNVERIFIED, field=label, note="the field does not show what was typed")

    def _field(self, page: Any, label: str) -> Any:
        for exact in (True, False):
            tries = [page.get_by_label(label, exact=exact)]
            tries.append(page.get_by_placeholder(label, exact=exact))
            tries += [page.get_by_role(role, name=label, exact=exact) for role in _FIELDS]
            for found in tries:
                if visible := _visible(found):
                    return visible[0]
        return None


@dataclass(frozen=True)
class PagePin:
    """What an approved click is also tied to: the page it was asked on."""

    session: BrowserSession

    def take(self, inputs: Mapping[str, str]) -> Mapping[str, str]:
        try:
            url = self.session.run(lambda browsing: str(browsing.page.url), 15.0)
        except NoWindow:
            url = ""
        return {"url": url}

    def describe(self, snap: Mapping[str, str]) -> str:
        return f"\nOn page: {url_for_log(snap['url'])}" if snap["url"] else "\nNo page is open."

    def diff(self, approved: str, snap: Mapping[str, str]) -> str | None:
        if self.describe(snap) in approved:
            return None
        return "the browser is on a different page now"
