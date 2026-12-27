"""Run `evals/companion-v1.yaml` once against a free-tier chat model and keep the replies.

A text stand-in for the live voice, for the owner to judge: the same persona, voice rules and
manner block. Nothing is scored. No name of his, memory or other data is sent. The key is read
from the credential store and never printed.
"""

# ruff: noqa: T201 - a script that reports on the console

from __future__ import annotations

import sys
import time
from pathlib import Path

import yaml
from google import genai
from google.genai import types

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.app.team.companion import Companion
from aos.domain.team.companion import speaking_style
from aos.domain.team.members import ASSISTANT, roster
from aos.voice_app.persona import instruction

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "_bmad-output/implementation-artifacts/evidence/phase5/companion-replies.md"
PAUSE_S = 13.0
MODELS = ("gemini-3.5-flash", "gemini-3.1-flash-lite")
"""Free-tier text models; the live voice is a Gemini model too."""


def system_for(case: dict[str, object], persona: str, name: str) -> str:
    store = Companion()  # in memory: the owner's own choices are not touched
    store.update(
        {"mode": str(case.get("mode", "companion")), "flirting": bool(case.get("flirting", True))}
    )
    manner = store.manner(owner_speaking=bool(case.get("owner_speaking", True)))
    said = instruction(persona, name, "the owner", str(case.get("context", "")))
    return f"{said}\n\n{speaking_style(ASSISTANT)}\n\n{manner}"


def ask(key: str, model: str, system: str, said: str) -> str:
    client = genai.Client(api_key=key)
    answer = client.models.generate_content(
        model=model,
        contents=said,
        config=types.GenerateContentConfig(system_instruction=system, temperature=0.8),
    )
    return str(answer.text or "").strip()


def reply(key: str, system: str, said: str) -> tuple[str, str]:
    failures: list[str] = []
    for model in MODELS:
        try:
            text = ask(key, model, system, said)
        except Exception as failure:  # quota, a retired model, no network
            failures.append(f"{model}: {type(failure).__name__} {getattr(failure, 'code', '')}")
        else:
            if text:
                return text, model
            failures.append(f"{model}: empty reply")
    return "", "; ".join(failures)


def main() -> int:
    key = KeyringSecretStore().get("gemini_api_key")
    if not key:
        print("no gemini_api_key in the credential store; nothing was run")
        return 1
    cases = yaml.safe_load((ROOT / "evals/companion-v1.yaml").read_text(encoding="utf-8"))["cases"]
    hers = next(m for m in roster("Chief") if m.key == ASSISTANT)
    lines = [
        "# Sample replies (text stand-in for the voice), for the owner to judge",
        "",
        f"Run {time.strftime('%Y-%m-%d %H:%M')}. Not scored.",
        "Text only: no tools and no data were given, so any alarm, meeting, log check or sent "
        "message it mentions is invented.",
    ]
    failed = 0
    for case in cases:
        text, model = reply(key, system_for(case, hers.brief, hers.name), str(case["say"]))
        failed += not text
        lines += ["", f"## {case['id']}: {case['note']}", "", f"He: {case['say']}", ""]
        lines.append(f"Reply ({model}): {text}" if text else f"FAILED: {model}")
        print(case["id"], "ok" if text else f"FAILED {model}", flush=True)
        time.sleep(PAUSE_S)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(cases) - failed} of {len(cases)} answered -> {OUT}")
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
