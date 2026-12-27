---
title: 'JARVIS 2.0 phase 8: many computers, one assistant'
type: 'feature'
created: '2026-12-27'
status: 'approved'
baseline_commit: 'c8c2b23 plus the uncommitted phase 1-6 work'
---

## Intent
"Open Chrome on my Mac" from Telegram or by voice must run on the Mac, be checked there, and be answered once. The active computer (phase 1) is
the hub; a computer on standby is a Desktop Agent. The owner allowed a private, authenticated, Tailscale-only connection.

## Design
- **Hub listener** (only on the active computer, only when `[devices] enabled = true`, default false): a SEPARATE small ASGI app on its own port
  (default 8431) with only the agent routes. Bound to this computer's Tailscale address, never 0.0.0.0, a LAN address or loopback of the main API. No
  Tailscale address = no listener, with the reason shown. The main API on 127.0.0.1:8420 is never exposed or proxied. Peer address must be in
  100.64.0.0/10 or Tailscale's IPv6 range as well as authenticated. (Tailscale encrypts the traffic with WireGuard.)
- **Agent** (standby computer): connects OUT to the hub and long-polls for work, so no computer but the hub listens. It takes up no more than one idle thread.
- **Pairing:** the owner clicks "Add a computer" in the hub's app window: an 8-character one-time code, 5 minutes, 5 tries, one use. The agent makes an Ed25519 key pair
  (private key in its own OS keyring, never sent); the hub stores the public key, name, OS, capabilities and the date. The agent also pins the hub's public key, shown
  as a short fingerprint on both screens. Pairing needs the owner at both computers. Remove a computer = its key stops working at once.
- **Every message** is signed over (device id, purpose, body hash, time, nonce); 60 s clock window, replay cache, size limits, rate limits. Hub messages are signed too. A failed
  check is refused and recorded without detail to the sender.
- **Work items:** id, tool, inputs, expiry (60 s default), the hub's approval reference if any. Only the phase 4b allow-list. The agent runs them through ITS OWN `Executor` and
  switches: its owner's "computer control off", emergency stop and folder limits win over the hub. L2 needs an approval given on the hub for that exact device and
  inputs (fingerprint includes the device); L3 never travels. Each id runs at most once (kept across a restart); an unknown result is `unverified`, never retried.
- **Targets:** "on my Mac / laptop / office PC / <name>": the device names and aliases the owner set. No target = this computer; when he is on Telegram and no target is given = the active
  one, and the reply names it. Unknown or two matches = ask. Offline = "Your Mac is offline (last seen 21:40)", at once, not queued.
- **Wake word on several computers:** a standby computer that hears a name asks the hub first (name, loudness, detection time; no audio). The hub picks one within 250 ms (loudest; ties to the last used) and only that
  computer answers. Hub unreachable = the standby stays silent and shows why. Only one talk at a time.
- **Taking over** (phase 1) moves the hub: agents find the new hub from their list of paired computers. Pairings are per computer pair; say plainly what must be paired again.
- **Page:** Devices in Settings: this computer, others, online/last seen, OS, capabilities, aliases, add, rename, remove, listener state, recent work. Works in the native window.
- Unpaired data: no memory, chat history, secrets, biometrics or files travel. Results are short text plus status.

## Limits
Never commit, push, git stash / checkout / reset, start the live service, open the listener on the real Tailscale address, change the Tailscale configuration or firewall,
config.toml, secrets or the live database. Test with two processes on this computer, loopback only through a test-only switch that production settings cannot turn on.
New tables, if really needed, as an additive migration tested on a temporary copy; prefer a small state file. No assistant name in source. Files under 500 lines.
mac and linux folders: only new, same-named functions if needed, listed in the report.

## Tests
Pairing (wrong, expired, reused, brute force), forged, replayed, stale and oversized messages, wrong device, removed device, non-Tailscale peer, listener binding, main API not reachable through it,
expiry, once-only across restart, approval bound to device, agent's own switch wins, offline answer, target parsing, wake arbitration (two and three computers, tie, hub gone),
hub change. One end-to-end run with two processes: "open Notepad on <second>" with a fake desktop.
