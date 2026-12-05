"""`python run.py telegram-login`: sign the assistant's own Telegram account in, once.

Asks for the api id and api hash (from my.telegram.org) unless they are already stored, the
spare number's phone, and the code Telegram sends to it (three tries), plus the two-step
password if the account has one. The session string goes into the OS keychain; nothing is
written to a file and nothing secret is printed.
"""

from __future__ import annotations

import getpass
import importlib
from collections.abc import Callable
from typing import Protocol

from aos.adapters.channel.telegram_caller import API_HASH, API_ID, SESSION, Login, LoginError

TRIES = 3

Ask = Callable[[str], str]


class Store(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...


MakeLogin = Callable[[int, str], Login]


def _credential(store: Store, name: str, prompt: str, ask: Ask) -> str:
    value = (store.get(name) or "").strip()
    if value:
        return value
    value = ask(prompt).strip()
    if value:
        store.set(name, value)
    return value


def telegram_login(
    store: Store,
    ask: Ask = input,
    hidden: Ask = getpass.getpass,
    make: MakeLogin | None = None,
) -> int:
    """Run the login; 0 when the session is stored."""
    api_id = _credential(store, API_ID, "api id (my.telegram.org > API development tools): ", ask)
    api_hash = _credential(store, API_HASH, "api hash (input hidden): ", hidden)
    if not api_id.isdigit() or not api_hash:
        print("  The api id must be a number and the api hash must be given; nothing stored.")
        return 1
    phone = ask("The assistant's phone number, with country code (e.g. +91...): ").strip()
    if not phone:
        print("  No phone number given.")
        return 1
    try:
        login = (make or _real_login)(int(api_id), api_hash)
    except ImportError as missing:
        print(f"  Calling needs kurigram and py-tgcalls installed first ({missing}).")
        return 1
    try:
        return _sign_in(login, store, phone, ask, hidden)
    except LoginError as refusal:
        print(f"  {refusal}")
        login.close()
        return 1


def _sign_in(login: Login, store: Store, phone: str, ask: Ask, hidden: Ask) -> int:
    login.send_code(phone)
    for attempt in range(1, TRIES + 1):
        if login.sign_in(ask("The code Telegram sent to that number: ")):
            break
        print(f"  That code is not right ({TRIES - attempt} tries left).")
    else:
        login.close()
        print("  Three wrong codes; nothing stored. Run it again for a new code.")
        return 1
    for attempt in range(1, TRIES + 1):
        if not login.needs_password or login.password(hidden("Two-step password (hidden): ")):
            break
        print(f"  That password is not right ({TRIES - attempt} tries left).")
    else:
        login.close()
        print("  Three wrong passwords; nothing stored.")
        return 1
    store.set(SESSION, login.finish())
    print("  Signed in. The session is stored in the OS credential store.")
    print("  Set [telegram_caller] enabled = true and call_target in config.toml to use it.")
    return 0


def _real_login(api_id: int, api_hash: str) -> Login:
    return Login(api_id, api_hash, importlib.import_module)
