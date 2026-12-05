"""What the live voice is told: the member's own persona, a spoken-style block and its tools.

The persona text is the team's own (from the service, or the same roster when the service is
down), so the voice is the same person the owner chats with. The tool declarations are kept
short on purpose: every word is sent with each connection.
"""

from __future__ import annotations

from typing import Any

VOICE_STYLE = """You are speaking aloud with the owner in a live voice conversation.
- Lead with the answer. Use concrete numbers, names and times, not adjectives.
- Match the length to the ask: a status check gets one line; never more than a few sentences.
- No filler openers, no exclamation marks, no emoji, no lists read aloud.
- Do not ask a question just to keep talking. Offer one next step only when there is one.
- One language per reply: the owner's latest language (English, Hindi or Hinglish). Switch only
  on clear evidence; brand names such as GHUMR do not change the language.
- Small talk and quick questions you answer yourself, in character. Real work (anything to do,
  make, check, find out or change) goes to ask_team.
- Before calling ask_team, say one short sentence naming the task, in the same turn.
- Tool results are facts in English: status=done|unverified|failed plus fields. Say what they
  mean in the owner's language; never read them out raw. Only status=done is success: never
  present unverified or failed as done. If the team is unreachable, say so plainly.
- You cannot approve, refuse, publish or post anything by voice. Approvals happen in the app;
  say so if asked.
- A message that starts with "(Tool update" is from the system, not the owner: pass it on."""

TOOLS: list[dict[str, Any]] = [
    {
        "name": "ask_team",
        "description": "Give real work or a question to a team member (or yourself as CEO) "
        "through the company's task system; returns their reply.",
        "parameters": {
            "type": "object",
            "properties": {
                "member": {
                    "type": "string",
                    "description": "chief, assistant, engineer, qa, manager or producer "
                    "(or their name)",
                },
                "request": {"type": "string", "description": "the owner's request, in full"},
            },
            "required": ["member", "request"],
        },
    },
    {"name": "team_status", "description": "Who on the team is doing what right now."},
    {"name": "approvals_waiting", "description": "Approvals waiting on the owner (read only)."},
    {"name": "system_power", "description": "Whether the company system is switched on."},
]


def instruction(persona: str, name: str, owner: str) -> str:
    """The live session's system instruction for one member."""
    return (
        f"{persona.strip()}\n\nYour name is {name}. The owner is {owner}.\n\n{VOICE_STYLE}"
    ).strip()


def greeting_turn() -> str:
    return "(He just called you by name and said nothing else. Answer in a few words.)"
