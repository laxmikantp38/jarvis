# Browser control, music and video, file finder

## The browser window

The assistant has its own browser window, with its own profile under `data/<env>/browser-profile`.
It never opens or reads your own Chrome profile. It uses installed Chrome, else Edge, else
Playwright's Chromium (`python -m playwright install chromium`). Nothing is loaded until the first
call that needs it. The window closes after `idle_close_minutes` unless something is playing, and
when the service stops. If you close it by hand, the next open or play starts a new one. There is
no remote debugging port.

| Tool | What it does | Level |
|---|---|---|
| `browser.open`, `browser.search`, `browser.read` | open an address, search, read the page | L0 |
| `browser.tabs`, `browser.go`, `browser.scroll`, `browser.close` | tabs, back / forward / reload, scroll, close | L0 |
| `browser.fill` | type into a field found by its label; never submits | L1 |
| `browser.click` | click by visible name | L1, or L2 when risky |
| `media.play`, `media.control` | YouTube: play, pause, resume, next, previous, volume, mute, status | L0 |

Every result is `done` (read back from the page or player), `unverified` or a failure with its
reason. On Windows songs open once in the owner's own default browser (`own_browser.py`) and are read back from
Windows' media controls; elsewhere in the assistant's own window. While one plays, a small program
(`ad_skipper.py`) presses YouTube's own Skip button as soon as it is offered, with a pointer of its own:
the owner's mouse never moves.
`media.play` says done only when the video is not paused and its time moves forward.

The Chief of Staff holds `browser.*`, `media.*` and `files.*`. The browser and media tools are held
while the system is switched off or this computer is on standby (`browser.read` and `browser.close`
still work), and are never run by a read-only job or an evaluation.

## What is refused

- Anything but http and https. Loopback, private, link-local and Tailscale addresses, and names that
  do not resolve. Every connection goes through a filter on this computer that looks the name up
  once, checks every address and connects to the checked one, so redirects, popups, frames,
  WebSockets and DNS rebinding are covered. A route handler checks each request too.
- Downloads (cancelled), file choosers, camera / microphone / location / notification prompts, and
  links that would open another program.
- Typing into password, one-time code, card, CVV and bank fields, and pressing a button that would
  submit such a form.
- Getting past a captcha, bot check, sign-in wall or region block. The result says what stopped it.
- Advertisements are neither blocked nor skipped; the result says one is playing first.

A click that sends, pays, buys, deletes, submits, signs in, subscribes, follows, posts, publishes,
accepts terms, installs, downloads or transfers waits for your approval, judged both on the name
asked for and on what the control really says. The approval is tied to the page it was asked on.
The word list is `_RISKY` in `app/execution/desktop_match.py`.

Cookie banners are rejected. Only when a consent wall offers no other way on are they accepted, and
the result says so. Typed text is not written to the action record, and addresses are recorded
without their query (a YouTube video keeps its id).

## File finder

`files.find` (name words, type, changed since), `files.large`, `files.duplicates` (size, then hash)
and `files.usage` (disk and folder sizes), all read only and inside `[access] roots`. Each stops
after 20 seconds or 200,000 files and says so. Links, junctions, `.git`, `node_modules`, virtual
environments and the recycle bin are not walked.

## Quick commands (voice, chat, Telegram)

"Open Chrome", "play songs from 2011", "pause", "close it" run without the team model, through
`POST /api/computer/act` and the same executor as the team's own calls.

- Allowed: `desktop.open/window`, `browser.open/search/tabs/go/scroll/close`, `media.play/control`,
  `files.find/large/usage`, `system.info`, `system.screenshot`. Never typing, clicking, filling,
  scripts, power, ending processes, publishing or anything at L3.
- A call that needs approval asks for one and runs only after it is granted in the app or on
  Telegram. A spoken or typed "yes" to a command is not an approval of it.
- Chat and Telegram: only short, plain orders in English or Hinglish, from your own chat. Negated,
  joined or quoted messages go to the team as before; a forwarded or group message is refused
  whole, since the words are not yours. "stop" and a bare "next"
  keep their old meaning, except that "next" means the next song while music was the last thing done.
- While a talk is open the player is lowered to `[computer] talk_volume` and then put back.
- The Desktop Control page switches it all off, shows what runs and the last 20 actions, and has a
  Stop button. The emergency stop also pauses the music and cancels a running browser call (by
  closing the browser window).
