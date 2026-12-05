# Morning setup — 10 minutes

Everything is built and running. It starts by itself at login (hidden), and the
office is at **http://127.0.0.1:8420**. These keys switch on the parts that need
an outside service. Store each one from `D:\projects\jarvis`:

```
python run.py --set-secret <name>
```

Then send **`reload`** on Telegram (or just wait — the model key is picked up on
the next message by itself).

## 1. The brain — required

| Name | Where |
|---|---|
| `anthropic_api_key` | console.anthropic.com → API keys |

Without this the team says "no model key" instead of working. Model and effort
are in `config.toml` under `[model]` (default `claude-opus-5-5`, effort `high`).

## 2. Voice, vision and video - the same NVIDIA key

There is no other media provider. `nvidia_api_key` (stored in step 1 or on the
AI Control Center) also gives you:

| What | How |
|---|---|
| Spoken replies, voice commands, Telegram voice notes (Hindi and English) | Magpie TTS, Parakeet and Whisper ASR |
| Product-photo and video understanding in the Content Studio | Nemotron vision model |
| Videos | Template videos edited from the product's photos (labelled as such); AI footage switches on by itself if Cosmos ever answers for your key |

Pick the voices and test them under AI Control Center, Voice. See what works
today under AI Control Center, Capabilities. Optional background music for
template videos: put `.mp3` or `.wav` files in a folder and set `music_folder`
under `[studio]` in `config.toml`.

## 3. Social accounts — needed to publish

Per brand (`ghumr`, `bazaar`):

1. In Meta Business, have a **Facebook Page** with the **Instagram business
   account** linked to it.
2. Make a Meta app → get a **long-lived Page access token** with
   `pages_manage_posts`, `pages_read_engagement`, `instagram_basic`,
   `instagram_content_publish`.
3. Put the ids in `config.toml` under that brand:
   `facebook_page_id = "..."`, `instagram_user_id = "..."`
4. `python run.py --set-secret meta_token_ghumr` (and `meta_token_bazaar`).

YouTube Shorts (optional): set `youtube = true` for the brand, then store
`youtube_client_id`, `youtube_client_secret`, `youtube_refresh_token_ghumr`
(OAuth refresh token with the `youtube.upload` scope).

## 4. Repositories — for the engineer

`gh auth login` once, so it can open PRs and issues. It never pushes to main.

## How to use it

- **Telegram**: just talk. Short questions are answered in the same message;
  longer jobs reply "on it" and report back. `@meera plan this week for ghumr`,
  `@kabir make a post for <product url>`, `team`, `jobs`, `reload`.
- **Approvals** arrive on Telegram with **Approve / Deny buttons** — publishing,
  shell/PowerShell, killing processes, power, pushes and PRs all ask first.
  To let the shell run without asking, set `trusted_shell = true` in
  `[access]`; to let posts go out without asking, `auto_publish = true` in
  `[marketing]`. Both are off on purpose.
- **Office page**: click anyone to talk to them; 🎙 to speak (Chrome/Edge),
  🔈 to have replies read aloud.
- **Autopilot**: every day at 09:30 Meera plans and the team makes the day's
  posts (a video on Mon/Wed/Fri). Change it in `[marketing]`.
- Stop starting at login: `python run.py --remove-autostart`.
