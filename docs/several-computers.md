# Several computers

Any computer can be the **main computer**. Exactly one is at a time; the others are on **standby**.
Each computer keeps its own database for now: tasks, alarms, approvals, jobs and history made on one do
not appear on another, and do not come across when the main computer changes. A shared database is a later
phase.

| | Main computer | Standby |
|---|---|---|
| Reads the Telegram bot and sends to it | yes | no |
| Scheduled firings, alarms, automations, marketing run, reports, Chiku inbox, escalation | yes | no |
| Publishes and posts to social accounts | yes | refused, with the reason |
| Jobs queued before it stood by | run | wait, not marked as done |
| App, voice, direct chat, desktop tools, what you ask for here | yes | yes |

A reminder saved on a standby computer does not ring there; the voice says so.

## How it decides

All copies share one Telegram bot, and Telegram lets one of them read it at a time.

- At start a computer waits a few random seconds, then asks Telegram without taking any message. Another
  reader: standby. Quiet for the whole 20 s: main computer.
- A standby computer asks again every 5 minutes and takes over when it is free twice in a row.
- A main computer that sees unbroken conflict for 45 s steps down by itself.
- With no network, or no Telegram set up, it keeps its last role (first run: main, so local alarms ring).

## Making a computer the main one

In the app header of the standby computer press **Make this the main computer** and confirm. It takes about
two minutes; the other one steps down by itself and Telegram gets one short message naming the new one. Both
computers must run this version: an older copy does not step down, so stop it by hand.

## Fixing the role

`config.toml`:

```toml
[system]
role = "auto"   # or "active" / "standby"
```

A fixed role is never probed or changed. Do not set `active` on two computers.

## Asking one computer for something on another

"Open Chrome on my Mac", by voice, chat or Telegram, is done and checked there, and the answer names the
computer. Off until it is turned on:

1. Connect Tailscale on both computers, with the same account.
2. In `config.toml` on both: `[devices]` with `enabled = true`. Restart both.
3. Main computer: Settings > Devices > **Add a computer**. It shows an address and an 8-character code that
   works once, for 5 minutes and 5 tries.
4. Standby computer: Settings > Devices, type both, press **Pair**. The key shown on each screen for the other
   computer must match the key that computer shows for itself; if not, remove the pairing.
5. Give each computer a name and other names ("mac", "office").

If the standby computer cannot reach the address, the main computer's firewall may be blocking port 8431.
Allow it on the Tailscale network only, never on every network.

| | |
|---|---|
| What travels | the quick commands: apps, windows, media, browser, file search, status, screenshot |
| Never travels | files, chats, memory, passwords, shell, sign-in, payments, anything L3 |
| Who decides | the computer that does it: its own switch, folders and limits apply as if you were sitting there |
| Approval | asked on the main computer, for that computer and those exact inputs |
| No computer named | the one you are speaking to; Telegram means the main computer, and it says so |
| Name not clear | it asks; it never guesses |
| Offline | said at once, with when it was last seen; nothing is kept for later |
| Connection lost midway | "asked, not confirmed"; it is never run a second time |

The main computer listens on its Tailscale address only, and only while something is paired or a code is
open. That port has no page and no other API on it. Standby computers connect out and open no port.

**When the main computer changes**, the others connect to the new one by themselves, if they were paired with
it. A pairing is between two computers, so with three or more, pair each one once with every computer that may
become the main one: make it the main one, add a computer there, and join from the others.

**Wake word.** When several hear a name, the loudest one answers and the others show why they do not. No sound
is sent for this, only the name and how loud it was. A computer that gets no answer within 0.4 s, or cannot
reach the main computer, stays silent; the button, a clap and the app still open a talk there. With nothing
paired nobody is asked. "<Name>, emergency stop" is acted on by every computer that hears it and has the Groq
key, whichever one answers; for that, the few words after the name are transcribed there.

**Removing.** Settings > Devices > Remove works at once on that computer. Remove it on the other one too. For
a lost computer, remove it on every computer it was paired with, and in Tailscale.

The list is in `data/<environment>/`, with public keys only; this computer's private key is in its keyring
(`device_key_live`). Do not copy either to another computer.

## Where to see it

The header pill, `GET /api/system/role`, the health report (`GET /api/health`, which also lists what works
on this computer), the activity log, and `python run.py --check`.
