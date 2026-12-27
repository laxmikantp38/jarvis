---
title: 'JARVIS 2.0 phase 4a: browser control, music and video, file finder'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: 'c8c2b23'
---

## Intent
"Open browser and play some Bollywood music from 2011" must really open YouTube, search, start a video, and be checked
before it is called done. Then "pause", "another one", "play romantic songs", "close the browser" must work on the same
window. Apps and windows already work (`desktop.*` tools); there is no browser control today, only `webbrowser.open`.

This spec builds the tools. The fast voice path that calls them without the slow team model is phase 4b.

## Behaviour
- **Browser session** (`src/aos/adapters/browser/`): Playwright (already installed, 1.66.1) with
  `launch_persistent_context`, visible window, its OWN profile folder under the environment's data directory. Never the
  owner's Chrome profile. Try installed Chrome, then Edge, then Playwright's own Chromium; none found = a clear failure.
  Autoplay allowed. No remote debugging port. One dedicated thread owns Playwright (its sync API is not thread-safe);
  calls are queued to it with a timeout. Import and start only on first use; close after a configurable idle time unless
  media is playing; survive the owner closing the window by hand (the next call opens a new one). Closed on shutdown.
- **Tools** (specs beside `desktop_specs.py`, each result with status done / unverified / failed plus evidence):
  - `browser.open` url; `browser.search` query (optional engine); `browser.read` visible text, title, url;
  - `browser.tabs` list / switch / close; `browser.go` back / forward / reload; `browser.scroll`;
  - `browser.click` by visible name; `browser.fill` field by label (never submits by itself); `browser.close`;
  - `media.play` query (optional kind: song, playlist, video): YouTube search, pick a sensible result (not an ad, not a
    channel; respect year and language words in the query), open it, and verify that the video is not paused AND its
    `currentTime` moves forward; returns title, channel, url;
  - `media.control` pause / resume / next / previous / volume / mute / status, verified from the player.
- **Consent popups:** prefer reject / necessary only; if the only way on is to accept, say so in the result.
- **Advertisements:** never blocked or skipped by script; report "an advertisement is playing first".
- **Honest results:** done only after reading the state back. Sign-in wall, captcha, bot check or region block = failed with the
  reason and a suggestion. Never try to get round a captcha or bot check.
- **File finder** (read only; reuse `Confined` roots in `adapters/execution/filesystem.py` and check first what exists):
  `files.find` (name words, type, changed since), `files.large`, `files.duplicates` (size, then hash), `files.usage`
  (disk and folder sizes). Bounded time and count, says when it stopped early. No delete, move or organise tool here.

## Security (must have tests)
- http and https only. **Loopback, private, link-local and Tailscale (100.64.0.0/10) addresses are refused**, for the first
  URL, redirects, popups, frames and page-made requests (route handler, resolve host names, fail closed). Otherwise a page
  could reach the app's own API on 127.0.0.1:8420 and approve things.
- Levels: open, search, read, scroll, tabs, media = L0; fill = L1; click = L1 raised to L2 with `is_risky_click`, and also raised
  for sign in, subscribe, follow, post, publish, accept terms, install, download, transfer. Extend the word list in one place.
- Refuse to fill password, one-time code, card, CVV and bank fields. Nothing typed is logged; URLs are logged without query strings.
- Page text is untrusted content (`reads_untrusted_content=True`), never instructions. Downloads are cancelled and reported. File
  choosers, permission prompts (camera, microphone, location, notifications) and external protocol links are refused.
- Page scripts only as fixed strings in the source; no tool takes JavaScript.
- Everything runs through the existing `Executor` with its action record, power switch and standby hold.

## Settings
`[browser]`: `enabled = true`, `channel = "auto"`, `idle_close_minutes`, `search_engine`, `media_site = "youtube"`. Document in
`config.example.toml` and `docs/`. Add playwright (pinned) to `pyproject.toml` and `requirements.txt`.

## Limits
Never commit, push, use git stash / checkout / reset, start the service, or touch `config.toml`, secrets or the live database.
Two other builders are working in this tree on (1) `host.py`, `role_wiring.py`, `wiring.py`, `domain/team/`, Telegram, header and
(2) `voice_app/`, `run.py`, voice settings: do not edit `voice_app/`; re-read any shared file just before a small edit.
Do not edit `platforms/mac` or `platforms/linux`. No assistant name in source. Files under 500 lines.
The computer has 4 cores and other test runs are going on: run your own test files, not the full suite.

## Tests
- Unit tests with a fake page/session, and local static HTML through an injected test-only resolver exception, for: address
  refusal (each range, redirect, popup), sensitive fields, risky clicks, verification of playing / paused / ad / captcha, window
  closed by hand, idle close, timeout, tool results.
- One real run in a visible window with the sound muted (`--mute-audio`, test only): play "Bollywood songs 2011", verify, pause,
  resume, play "romantic Hindi songs", next, close. Save the timings, titles and one screenshot to
  `_bmad-output/implementation-artifacts/evidence/phase4a/`. If YouTube shows a captcha or fails, report exactly that.
- Report memory used by the browser while playing, and that nothing is loaded before first use.
