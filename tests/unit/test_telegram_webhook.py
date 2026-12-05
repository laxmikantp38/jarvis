"""Tests for the standalone Telegram webhook example.

Everything runs with a fake bot: no real token, no Telegram registration,
no polling, and no outbound messages.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from telegram import Update

from examples.telegram_webhook_example import (
    Settings,
    app,
    build_bot,
)

SECRET = "test-secret_1234567890-ABC"
WEBHOOK_URL = "https://bot.example.test"
TOKEN = "123456:TEST-TOKEN"  # deliberately fake; never used by a real connection


@pytest.fixture
def configured_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("AOS_TELEGRAM_TOKEN", TOKEN)
    monkeypatch.setenv("AOS_TELEGRAM_WEBHOOK_URL", WEBHOOK_URL)
    monkeypatch.setenv("AOS_TELEGRAM_WEBHOOK_SECRET", SECRET)
    yield


@pytest.fixture
def fake_application() -> Application:
    """A real Application and update queue with all network calls mocked."""
    with patch("telegram.request.HTTPXRequest") as request_class:
        request = AsyncMock()
        request_class.return_value = request
        application = build_bot(Settings(TOKEN, WEBHOOK_URL, SECRET))
        application.bot._bot_user = None  # type: ignore[attr-defined]
        # Avoid network during Application.initialize(); parsing updates needs only bot identity for some fields.
        application.bot._me = None  # type: ignore[attr-defined]
        return application


@pytest.fixture
def client(
    configured_environment: None,
    fake_application: Application,
) -> Iterator[TestClient]:
    """Use the app's real lifecycle with only Telegram's two network calls mocked."""
    fake_application.initialize = AsyncMock()  # type: ignore[method-assign]
    fake_application.start = AsyncMock()  # type: ignore[method-assign]
    fake_application.stop = AsyncMock()  # type: ignore[method-assign]
    fake_application.shutdown = AsyncMock()  # type: ignore[method-assign]
    fake_application.bot.set_webhook = AsyncMock(return_value=True)  # type: ignore[method-assign]
    fake_application.bot.delete_webhook = AsyncMock(return_value=True)  # type: ignore[method-assign]

    with patch("examples.telegram_webhook_example.build_bot", return_value=fake_application):
        with TestClient(app) as test_client:
            yield test_client


def message_payload(update_id: int = 123, text: str = "hello") -> dict[str, object]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": 1,
            "date": 1700000000,
            "chat": {"id": 42, "type": "private"},
            "from": {"id": 42, "is_bot": False, "first_name": "Test"},
            "text": text,
        },
    }


def test_valid_update_is_parsed_and_queued(client: TestClient, fake_application: Application) -> None:
    response = client.post(
        "/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
        json=message_payload(),
    )

    assert response.status_code == 200
    assert fake_application.update_queue.qsize() == 1
    update = fake_application.update_queue.get_nowait()
    assert isinstance(update, Update)
    assert update.update_id == 123
    assert update.message is not None
    assert update.message.text == "hello"


@pytest.mark.parametrize("headers", [{}, {"X-Telegram-Bot-Api-Secret-Token": "wrong"}])
def test_missing_or_wrong_secret_is_not_accepted(client: TestClient, fake_application: Application, headers: dict[str, str]) -> None:
    response = client.post("/telegram", headers=headers, json=message_payload())

    assert response.status_code == 404
    assert fake_application.update_queue.empty()


def test_malformed_json_does_not_enqueue(client: TestClient, fake_application: Application) -> None:
    response = client.post(
        "/telegram",
        headers={
            "X-Telegram-Bot-Api-Secret-Token": SECRET,
            "Content-Type": "application/json",
        },
        content=b"{not-json",
    )

    assert response.status_code == 400
    assert fake_application.update_queue.empty()


def test_non_object_json_does_not_enqueue(client: TestClient, fake_application: Application) -> None:
    response = client.post(
        "/telegram",
        headers={"X-Telegram-Bot-Api-Secret-Token": SECRET},
        json=[1, 2, 3],
    )

    assert response.status_code == 400
    assert fake_application.update_queue.empty()


def test_oversized_update_is_rejected_before_queueing(client: TestClient, fake_application: Application) -> None:
    response = client.post(
        "/telegram",
        headers={
            "X-Telegram-Bot-Api-Secret-Token": SECRET,
            "Content-Length": "1048577",
        },
        content=b"{}",
    )

    assert response.status_code == 413
    assert fake_application.update_queue.empty()


def test_health_does_not_require_secret_or_send_message(client: TestClient, fake_application: Application) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    fake_application.bot.send_message.assert_not_called()


def test_startup_registers_secret_and_https_path(client: TestClient, fake_application: Application) -> None:
    fake_application.bot.set_webhook.assert_awaited_once_with(
        url=f"{WEBHOOK_URL}/telegram",
        secret_token=SECRET,
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False,
    )


def test_echo_replies_only_to_the_sender() -> None:
    application = build_bot(Settings(TOKEN, WEBHOOK_URL, SECRET))
    update = Update.de_json(message_payload(text="hello"), bot=application.bot)
    assert update is not None
    assert update.effective_message is not None
    update.effective_message.reply_text = AsyncMock()  # type: ignore[method-assign]
    context = type("Context", (), {})()

    from examples.telegram_webhook_example import echo

    asyncio.run(echo(update, context))

    update.effective_message.reply_text.assert_awaited_once_with("Echo: hello")


@pytest.mark.parametrize(
    ("environment", "message"),
    [
        ({"AOS_TELEGRAM_TOKEN": ""}, "AOS_TELEGRAM_TOKEN"),
        ({"AOS_TELEGRAM_WEBHOOK_URL": "http://insecure.test"}, "HTTPS"),
        ({"AOS_TELEGRAM_WEBHOOK_SECRET": "spaces are bad"}, "A-Z"),
    ],
)
def test_unsafe_or_missing_configuration_fails_startup(
    monkeypatch: pytest.MonkeyPatch,
    environment: dict[str, str],
    message: str,
) -> None:
    monkeypatch.setenv("AOS_TELEGRAM_TOKEN", TOKEN)
    monkeypatch.setenv("AOS_TELEGRAM_WEBHOOK_URL", WEBHOOK_URL)
    monkeypatch.setenv("AOS_TELEGRAM_WEBHOOK_SECRET", SECRET)
    for key, value in environment.items():
        monkeypatch.setenv(key, value)

    with pytest.raises(RuntimeError, match=message):
        with TestClient(app):
            pass
