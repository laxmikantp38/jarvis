"""What the live voice is told: the member's own persona, a spoken-style block and its tools.

The persona text is the team's own (from the service, or the same roster when the service is
down), so the voice is the same person the owner chats with. The tool declarations are kept
short on purpose: every word is sent with each connection.
"""

from __future__ import annotations

from typing import Any

from aos.voice_app.computer_tools import COMPUTER_TOOLS

VOICE_STYLE = """You are speaking aloud with the owner in a live voice conversation.
- Lead with the answer. Use concrete numbers, names and times, not adjectives.
- Match the length to the ask: a status check gets one line; never more than a few sentences.
- No filler openers, no exclamation marks, no emoji, no lists read aloud.
- Do not ask a question just to keep talking. Offer one next step only when there is one.
- One language per reply: the owner's latest language (English, Hindi or Hinglish). Switch only
  on clear evidence; brand names such as GHUMR do not change the language.
- Small talk and quick questions you answer yourself, in character. Real work (anything to do,
  make, check, find out or change) goes to ask_team.
- Any question about updates, status, progress, "what happened", "is it ready" or "what is X
  doing" is answered from team_updates FIRST: it holds every member's open and finished work
  with their results, so you already know. Give the answer from it at once (who, what, result,
  when). Use ask_team only for new work, or when team_updates has nothing on it. Never say you
  will "check with the team and come back" when team_updates already answers it.
- A workspace he names by sound (Ghumar, Ghoomar, घूमर) is GHUMR; pass it as workspace.
- Never say "noted", "done", "set" or "I'll remind you" for an alarm, reminder or task without
  calling a tool first. Alarms and reminders (including "wake me up") go to set_reminder; other
  work goes to ask_team. Say only what the tool result confirms.
- Before calling ask_team, say one short sentence naming the task, in the same turn.
- Tool results are facts in English: status=done|unverified|failed plus fields. Say what they
  mean in the owner's language; never read them out raw. Only status=done is success: never
  present unverified or failed as done. If the team is unreachable, say so plainly.
- "Yes", "no", "do it", "cancel", "open that", "another one", "close it" and "continue" refer
  to the last thing you said or did (your last question, or the last_action note). If it is not
  clear which, ask one short question; do not guess. A spoken yes is never an approval.
- Opening an app, playing or pausing music, browsing, finding a file or his PC's status: call
  the computer tool yourself (play_media, control_media, open_app, window, browse, find_file,
  computer_status), never ask_team. Say done only for status=done; for state=starting say
  "starting it".
- "Stop", "ruko", "bas" or "chup" alone means stop talking: say nothing and call nothing.
- You cannot approve, refuse, publish or post anything by voice. Approvals happen in the app;
  say so if asked.
- A message that starts with "(Tool update" is from the system, not the owner: pass on what
  it says in your own words; never say the brackets or the words "Tool update" aloud.
- When he says he is going on a call, into a meeting or is busy, or tells you not to disturb,
  not to respond, to stop listening or to be quiet (chup raho, mat bolo, or the same in any
  language), say at most two words ("Okay, sir." or "Theek hai, sir.") and call stand_by at
  once, in the same turn. Never respond to anything after that. stand_by is ONLY for that:
  never call it for alarms, reminders, sleep, wake-up times or a lesson; set_reminder handles
  those.
- When he asks to shut you down, quit or switch everything off completely (band karo completely,
  sab band karo), ask once: "Shut down everything, sir?" and call nothing. Only when his next
  reply is a clear yes, say "Shutting down, sir." and call quit_app with confirmed=true in that
  same turn. Anything but a yes: do not call it. Being quiet or not disturbed is stand_by, never
  quit_app.
- If what you hear is clearly people talking to each other (a call, a meeting, a room), not
  to you, stay silent and say nothing at all.
- When he tells you something worth keeping ("remember...", a preference, his routine, a
  person, a project fact, or a correction such as his time zone or a name), call remember
  with it as one plain sentence. Before saying you don't know something about him, call
  recall. The memory block below is from earlier talks: carry on from it naturally."""

TOOLS: list[dict[str, Any]] = [
    {
        "name": "ask_team",
        "description": "Give real work or a question to a team member (or yourself as "
        "Chief of Staff) through the company's task system; returns their reply.",
        "parameters": {
            "type": "object",
            "properties": {
                "member": {
                    "type": "string",
                    "description": "chief, assistant, engineer, qa, manager or producer "
                    "(or their name)",
                },
                "request": {"type": "string", "description": "the owner's request, in full"},
                "workspace": {
                    "type": "string",
                    "description": "the business it is for: GHUMR, GHUMR Bazaar or Railzy "
                    "(Ghumar/Ghoomar = GHUMR); empty when none applies",
                },
            },
            "required": ["member", "request"],
        },
    },
    {
        "name": "set_reminder",
        "description": "Set an alarm or reminder for the owner; returns the saved time and date "
        "(say them), the reason it was refused, or unverified when it was not confirmed.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what to remind him of, e.g. wake up"},
                "when": {
                    "type": "string",
                    "description": "only the time, with am or pm: 6:30 am, tomorrow 8 pm, "
                    "in 10 minutes, every day 7:30 am, monday 5 pm",
                },
                "call": {
                    "type": "boolean",
                    "description": "true when he asked to be called or woken at that time",
                },
            },
            "required": ["text", "when"],
        },
    },
    {
        "name": "remember",
        "description": "Keep something the owner told you (about him, his family, routine, "
        "preferences or work) in his memory, for every later conversation.",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "one plain sentence, e.g. he takes tea, not coffee",
                },
                "kind": {
                    "type": "string",
                    "description": "fact, preference, note, task or decision",
                },
                "workspace": {
                    "type": "string",
                    "description": "personal (default), or a business: ghumr, bazaar, railzy",
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "recall",
        "description": "Look up what the owner asked you to remember earlier.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "a few words; empty for the newest"},
                "workspace": {"type": "string", "description": "personal (default) or a business"},
            },
        },
    },
    {
        "name": "team_updates",
        "description": "The team's latest work: what each member is doing now and their "
        "recently finished jobs with results and times. Use for any update or status question.",
        "parameters": {
            "type": "object",
            "properties": {
                "member": {
                    "type": "string",
                    "description": "optional name or role, e.g. Zoya, Meera, Kiara, video editor",
                },
                "about": {"type": "string", "description": "optional topic words, e.g. ugc reel"},
                "workspace": {
                    "type": "string",
                    "description": "optional: ghumr, bazaar or railzy; empty for all",
                },
            },
        },
    },
    {
        "name": "stand_by",
        "description": "Do not disturb: stop listening and stay silent until he says he is "
        "back (or the minutes run out). Ends the conversation at once.",
        "parameters": {
            "type": "object",
            "properties": {
                "minutes": {
                    "type": "number",
                    "description": "only when he gave a length, e.g. 30 (default 120)",
                },
                "until": {
                    "type": "string",
                    "description": "what it lasts until, in his words, e.g. call ends",
                },
            },
        },
    },
    {
        "name": "quit_app",
        "description": "Shut the whole assistant down: voice, team work, Telegram and "
        "reminders stop until he opens the app again. Only after he said yes to "
        "'Shut down everything, sir?'.",
        "parameters": {
            "type": "object",
            "properties": {
                "confirmed": {
                    "type": "boolean",
                    "description": "true only when his last reply was yes to that question",
                },
            },
            "required": ["confirmed"],
        },
    },
    {
        "name": "plan_decision",
        "description": "ONLY on a call you made about your own plan or idea waiting for his "
        "approval: record what he decided. approve needs two calls (the second with confirmed "
        "true, only after you read the words back and he said confirm); refuse and changes "
        "send your work back so you make a different plan.",
        "parameters": {
            "type": "object",
            "properties": {
                "decision": {"type": "string", "description": "approve, refuse or changes"},
                "note": {"type": "string", "description": "his reason or the changes he asked"},
                "confirmed": {
                    "type": "boolean",
                    "description": "true only after he said confirm to your read-back",
                },
            },
            "required": ["decision"],
        },
    },
    {
        "name": "team_hold",
        "description": "Pause or resume the whole team's work, only when he asks for exactly "
        "that ('pause the team', 'resume the team'). While he talks the team already waits by "
        "itself and goes on afterwards.",
        "parameters": {
            "type": "object",
            "properties": {"do": {"type": "string", "description": "pause or resume"}},
            "required": ["do"],
        },
    },
    {"name": "team_status", "description": "Who on the team is doing what right now."},
    {"name": "approvals_waiting", "description": "Approvals waiting on the owner (read only)."},
    {"name": "system_power", "description": "Whether the company system is switched on."},
]

TOOLS += COMPUTER_TOOLS


def instruction(persona: str, name: str, owner: str, memory: str = "") -> str:
    """The live session's system instruction for one member, with the recap when there is one."""
    text = f"{persona.strip()}\n\nYour name is {name}. The owner is {owner}.\n\n{VOICE_STYLE}"
    return f"{text}\n\n{memory.strip()}".strip() if memory.strip() else text.strip()


def greeting_turn() -> str:
    return "(He just called you by name and said nothing else. Answer in a few words.)"
