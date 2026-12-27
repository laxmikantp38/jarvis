# Jarvis secrets: index (names only, no values)

Stored in Windows Credential Manager under the service `aos` (entries look like `<name>@aos`).
Listed 2026-12-27: 26 entries. This file never holds a value.

- See or edit a value: Windows Credential Manager → Windows Credentials → the `@aos` entries.
- Replace a value: `.venv\Scripts\python.exe run.py --set-secret <name>`.

## AI providers

| Name | Used for |
|---|---|
| `openai_api_key` | OpenAI (first choice for some media) |
| `gemini_api_key` | Gemini: live voice calls, backup reel checker (no price on screen) |
| `nvidia_api_key` | NVIDIA: team model, vision, speech, free video |
| `nvidia_api_key_previous` | The old NVIDIA key; delete once the new one is confirmed |
| `groq_api_key` | Groq models |
| `openrouter_api_key` | OpenRouter models |
| `moonshot_api_key` | Moonshot (Kimi) models |
| `huggingface_token` | Hugging Face |
| `atlascloud_api_key` | Atlas Cloud |
| `elevenlabs_api_key` | ElevenLabs voices (assistant and Kabir) |

## Social media

| Name | Used for |
|---|---|
| `meta_token_ghumr` | Facebook Page "Ghumr" and Instagram @ghumr.in |
| `meta_token_ghumr_system` | Meta system-user token for GHUMR |
| `meta_token_bazaar` | GHUMR Bazaar Meta token (Bazaar on hold) |
| `youtube_client_id` | YouTube OAuth app |
| `youtube_client_secret` | YouTube OAuth app |
| `youtube_refresh_token_ghumr` | Upload access to the @Ghumr channel |

## Telegram

| Name | Used for |
|---|---|
| `telegram_token` | The Telegram bot (approvals, messages) |
| `telegram_caller_api_id` | The calling account (reminder calls) |
| `telegram_caller_api_hash` | The calling account |
| `telegram_caller_session` | The calling account's login session |

## Google, GHUMR, other

| Name | Used for |
|---|---|
| `google_reporting_sa` (+ `.part0`, `.part1`, `.part2`) | Service-account key for GA4, Search Console, Merchant Center (split because it is long) |
| `bi_api_key_ghumr` | Read-only access to GHUMR store data |
| `cloudflare_api_key` | Cloudflare |

## Made by the program

| Name | Used for |
|---|---|
| `identity_key_live`, `identity_key_dev` | The key of the encrypted voice and face profiles (Settings > People and voices). Made at the first enrolment, changed at every deletion. Never copy it: without it the profiles are locked and people enrol again |
| `device_key_live`, `device_key_dev` | This computer's own key for its paired computers (Settings > Devices). Made the first time it is needed. Never copy it to another computer: two computers would be taken for one. Without it, pair again |

## Not in the keyring

- `CHIKU_BRIDGE_TOKEN`: Windows user environment variable (Chiku bridge). On a Mac it is in the Keychain as
  `chiku_bridge_token`, set by `scripts/mac/chiku-autostart.sh`.
- No `anthropic_api_key` is stored.
