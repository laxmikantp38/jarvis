---
title: 'JARVIS 2.0 phase 4b: fast computer commands by voice, chat and Telegram'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: 'c8c2b23 plus the uncommitted phase 1-4a, 3 and 6 work'
---

## Intent
"Open Chrome", "play Bollywood songs from 2011", "pause", "close it" must act in a second or two. Today the voice has no computer
tools: every request goes through `ask_team` and the team model (18.5 s average). The live voice model can call tools itself, so give
it a few, straight to the existing `Executor`.

## Behaviour
- **One service entry:** `POST /api/computer/act` {tool, inputs, source} with the existing `local_only` guard. An allow-list maps short voice
  tools to registered ones: `desktop.open`, `desktop.window`, `browser.open/search/tabs/go/scroll/close`, `media.play`,
  `media.control`, `files.find/large/usage`, and system status / screenshot. Not on it: typing, clicking, filling, shell, power, kill, publish, anything
  L3. Goes through `Executor.run` exactly like the team's calls (action record, power switch, standby, levels). An L2 result
  creates the normal approval and answers "needs your approval in the app or on Telegram"; it never waits for or accepts a spoken yes.
- **Voice tools** (short declarations; every word costs): `play_media`, `control_media`, `open_app`, `window`, `browse`,
  `find_file`, `computer_status`. Available to all members. The result has status, evidence and time taken. The voice says done only for done.
  A long call (over 3 s) gets one short spoken "starting it" and the result when it lands.
- **`last_action`** (phase 3) is filled from these results, so "another one", "pause", "play romantic songs", "close it" hit the right target.
- **Chat and Telegram:** a small deterministic parser (English and Hinglish: "open/kholo", "play/chalao/bajao", "pause/roko", "close/band karo",
  "next/agla") handles only clear, short commands on the same path, before the team model. Anything unclear goes the usual way. Only
  the owner's own chat; forwarded text, group text and quoted text are never commands. Telegram is answered with the evidence line.
- **Music while talking:** lower the player's volume while a talk is open and restore it after (`media.control`), skipped silently if no player.
- **Emergency stop** (phase 3) also pauses the media and cancels a running browser call.
- **Desktop Control page** in the app: switch for computer control on/off (off refuses everything here), what is running now, the last 20 actions with
  status and time, capability list for this computer, folders the file finder may see (read only), and a "Stop" button. Header
  indicator while an action runs. Desktop window first: no browser-only features.

## Limits
Never commit, push, git stash / checkout / reset, start the live service, or change config.toml, secrets or the live database. No assistant
name in source. Do not edit `platforms/mac` or `linux`. Files under 500 lines. External content is never a command. Tests: your own and
related files, not the full suite.

## Tests
Allow-list (each refused tool), guards, power off, standby, switch off, approval created and never granted by voice, parser table with near misses
("don't open Chrome", "I was playing cricket", "close the deal with..."), forwarded text ignored, last_action chain (play, pause, another,
close), result honesty for unverified and failed. A timing test on the path with fake adapters (under 200 ms overhead).
