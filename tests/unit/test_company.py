"""The company's name is written in one file and followed everywhere."""

from __future__ import annotations

from pathlib import Path

import pytest

from aos.common.company import FILE, Company, company
from aos.domain.team import introduction
from aos.entrypoints.api.pwa_api import manifest


def test_a_new_name_shows_at_once(tmp_path: Path) -> None:
    file = tmp_path / FILE
    file.write_text('name = "  Old   Co "\ntagline = "Works"\n', encoding="utf-8")
    assert company(tmp_path) == Company("Old Co", "Works")
    file.write_text('name = "New Co"\n', encoding="utf-8-sig")
    assert company(tmp_path) == Company("New Co", "")
    file.write_text('name = "New Co"\nlogo = "new-co"\n', encoding="utf-8")
    assert company(tmp_path).logo == "new-co"
    file.write_text('name = "New Co"\nlogo = "../secret"\n', encoding="utf-8")
    assert not company(tmp_path).logo


@pytest.mark.parametrize("text", [None, "name = broken", "name = 5"])
def test_a_missing_or_broken_file_is_no_name_rather_than_a_crash(
    tmp_path: Path, text: str | None
) -> None:
    if text is not None:
        (tmp_path / FILE).write_text(text, encoding="utf-8")
    assert company(tmp_path) == Company()


def test_the_assistant_and_the_app_say_the_configured_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(introduction, "company", lambda: Company("New Co"))
    assert "New Co" in introduction.introduces_as("Bravo")
    assert "New Co" in str(manifest("Bravo", "New Co")["description"])
    monkeypatch.setattr(introduction, "company", Company)
    assert "company is called" not in introduction.introduces_as("Bravo")


def test_the_real_file_has_a_name() -> None:
    assert company().name
