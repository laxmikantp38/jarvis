"""Shared by every unit test."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from aos.app.team.team import Team


@pytest.fixture(autouse=True)
def restore_agents() -> Iterator[None]:
    """`test_durable_jobs.build` patches the class, and other test files use that builder too."""
    original = Team._fresh_agent
    yield
    Team._fresh_agent = original  # type: ignore[method-assign]
