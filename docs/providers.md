# Providers and models

Every team model call goes through the AI gateway (`src/aos/app/ai/`). Providers, models and model lists
are data in the database, edited on the **AI Control Center** (`/ai`) or through `/api/ai/...`. Changes
apply to the next model call; no restart is needed.

## Concepts

- **Provider:** an endpoint plus the name of its key in the keyring. Kinds:
  - `openai-compatible`: any OpenAI-style chat API, given a base URL (NVIDIA, Groq, Cloudflare, OpenRouter,
    OpenAI, Moonshot ...);
  - `anthropic`: Claude;
  - `elevenlabs`: a voice provider. It has a key and a connection test, and no chat models.
- **Model:** a provider plus a model id, a label, capabilities (`chat`, `vision`, `image`, `video`, `tts`,
  `stt`, `embed`), optional prices (USD per 1M input and output tokens), a timeout (default 300 s, 10–1800),
  an optional context limit in tokens, and `no_thinking` (sends the switch that turns reasoning off; the
  NVIDIA VL model needs it). A model is referred to as `provider:model-id`, for example
  `nvidia:nvidia/nemotron-3-ultra-550b-a55b`.
- **Pricing:** a model is *free* only when both prices are set to 0. A model with no price is *unpriced* and
  counts as paid ("never assume a provider is free").
- **Model list:** an ordered list of at most 4 chat models. Each employee has one (keyed by member key), and
  there are four shared lists (below).

## Adding a provider

The AI Control Center tabs are: Model Providers (overview: default model and who uses what), Model Routing
(models), Agent Config (model lists), Usage & Cost, Budgets, Feedback, Keys & Providers, Health,
Evaluations, Voice and Capabilities.

On the **Keys & Providers** tab → "Add a provider":

1. Name (the id is made from it, for example "OpenRouter" → `openrouter`), kind, and for
   `openai-compatible` the base URL (must start with `http://` or `https://`).
2. Key name: leave empty to use `<id>_api_key`. It must end in `_api_key` or `_key`, use lowercase letters,
   digits and underscores, be unique, and not be `telegram_token` or another reserved name.
3. Paste the key (optional now, can be added later). The key goes straight to the OS keyring under service
   `aos`. The page only ever shows whether a key is stored, never the key.
4. **Test** the provider: it probes the endpoint and, when the provider lists its models, keeps that list
   for the model form.

API equivalents (all change requests must come from the interface's own origin):
`POST /api/ai/providers`, `POST /api/ai/providers/{id}` (rename, base URL, enable or disable),
`DELETE /api/ai/providers/{id}` (the key stays in the keyring), `POST|DELETE /api/ai/providers/{id}/key`,
`POST /api/ai/providers/{id}/test`.

### Key storage

- Keys live only in the OS credential store (Windows Credential Manager via `keyring`), service name `aos`.
  They are never written to the database, a file, a log or an API response; values read are registered with
  the log redactor.
- From a terminal: `python run.py --set-secret <entry_name>` (input hidden) and
  `python run.py --forget-secret <entry_name>`.
- If an environment variable with the upper-case entry name is set (for example `NVIDIA_API_KEY`), the
  provider card says the key comes from the environment, and the key cannot be changed from the page.

Keyring entries the code uses:

| Entry | Used for |
|---|---|
| `nvidia_api_key` | NVIDIA chat models, Magpie TTS, Parakeet/Whisper ASR, Nemotron VL vision |
| `anthropic_api_key` | Claude (provider `anthropic`, and the global `[model]` fallback when it is Claude) |
| `openai_api_key` | OpenAI (seeded name for the OpenAI provider) |
| `elevenlabs_api_key` | ElevenLabs voice (primary TTS) |
| `gemini_api_key` | Gemini Live, the in-service voice conversation |
| `groq_api_key` | Groq Whisper transcripts for the voice wake gate |
| `<id>_api_key` | Any provider added on the page, unless another name was given |
| `telegram_token` | The Telegram bot |
| `telegram_caller_api_id`, `telegram_caller_api_hash`, `telegram_caller_session` | The assistant's own Telegram account (calls and account messages), written by `run.py telegram-login` |
| `meta_token_<workspace>`, `youtube_client_id`, `youtube_client_secret`, `youtube_refresh_token_<workspace>` | Social publishing (none stored yet) |
| `higgsfield_key_id`, `higgsfield_key_secret` | Paid AI video (Higgsfield Seedance 2.5), only after each cost is approved on Telegram |

## Adding a model

**Model Routing** tab → "Add a model": provider, model id (pick from the tested listing or type it), label,
capabilities (tick at least one; a voice provider cannot have chat models), prices, timeout and context
limit. API: `POST /api/ai/models`, `POST /api/ai/models/enabled|timeout|context`, `DELETE /api/ai/models`.

### Model test

Before putting a model on a list, press **Test** (`POST /api/ai/models/test`). It asks three tiny fixed
questions: a one-word chat reply, a tool call, and, for a model marked as seeing, the colour of a generated
picture. No owner data is sent. Each part has 60 s; the result (chat, tools, vision, latency, time) is saved
on the model and shown on its row. Example from 2026-12-05: Nemotron 3.5 VL passed chat, tools and vision in
1.9 s; Nemotron 3 Ultra passed chat and tools in 3.2 s.

## Model lists and fallback

**Agent Config** tab (`pages/ai/AgentModels.tsx`): each member's ordered list, plus the shared lists. Rules when saving: at
most 4 models, no repeats, chat models only, enabled models on enabled providers only, and only vision models
on `task:vision`. Every saved change writes the previous version to history (50 kept per list); the
**history** view restores any earlier version (`GET /api/ai/history`,
`POST /api/ai/history/{id}/restore`). API: `POST /api/ai/employees/{member}`.

How a call walks the list (`app/ai/ladder.py`):

1. An active `/model` override's model goes first.
2. A preferred shared list goes next when the request uses one (`task:quick` for simple requests).
3. Then the member's own list; a member with no list uses the `default` list.
4. For each model in order: skipped if its provider has no key; skipped if the budget gate refuses it;
   skipped if it is cooling down (3 failures or timeouts in 15 minutes → 10 minutes off, see
   `[model] breaker_*`); otherwise called with its own timeout. The first answer wins.
5. The reply records which model answered and what was skipped or failed, and every attempt is written to
   the usage ledger.
6. If every model fails, the call fails with the reasons. If a member has no usable list at all, the global
   model from `[model]` in `config.toml` is the last resort (default `claude-opus-5-5` with
   `anthropic_api_key`, which is not stored today).

A turn containing images goes only to models that can see: the member's own vision models first, then
`task:vision`. If none can answer, the images are removed (the model is told so) and the member's normal
list answers.

### Shared lists

| List | Used for | Seeded with |
|---|---|---|
| `default` | Any member without a list of its own | (empty) |
| `task:quick` | Tried first for a simple request (complexity level 1, `[team] route_by_complexity`). After `[team] quick_steps` (4) steps the request counts as level 2 and continues on the member's list. | Nemotron 3 Ultra |
| `task:vision` | Turns with images, after the member's own vision models | Nemotron 3.5 VL |
| `task:verify` | The independent answer check (`[team] verify_answers`). The model that wrote the answer is never used to check it. | Nemotron 3 Ultra, Mistral Large 4 |

Seeded employee lists (first start, `app/ai/seeds.py`; all NVIDIA):

| Member | Seeded list |
|---|---|
| `chief`, `assistant` | Nemotron 3 Ultra → Mistral Large 4 |
| `engineer` | Kimi K3.1 Pro → Laguna XS 2.1 → Nemotron 3 Ultra |
| `qa` | Nemotron 3 Ultra → Kimi K3.1 Pro |
| `manager`, `producer` | Mistral Large 4 → Nemotron 3 Ultra |

The live lists have been edited since (for example, the Mona spec records her list as Nemotron 3 Ultra →
Groq GPT-OSS → Cloudflare GPT-OSS, carried over from the Chief of Staff's). The AI Control Center always shows the
current lists.

### Switching a model for a while

`/model <employee> <model> [for 2h|30m]` in chat or Telegram puts that model first for that employee (default
4 hours, at most 24 hours); `/model <employee> auto` clears it and `/model auto` clears every switch. The
chat's model picker does the same for 2 hours. Details in [employees.md](employees.md#changing-models).

## Budgets and free-only mode

The **Budgets** tab (`pages/ai/Budgets.tsx`, `GET|POST /api/ai/budgets`,
`DELETE /api/ai/budgets/{id}`, `POST /api/ai/budgets/free-only`):

- A budget is a monthly limit in USD for a scope: `global`, a provider, a model, a member or a workspace,
  with an alert line (default 80%).
- Month-to-date spend is summed from `model_usage.cost_usd` in the owner's time zone and cached for a
  minute.
- Before each **paid** model call the gate checks every budget that covers the call. At or over a limit,
  that model is skipped with the reason `budget reached: <budget>` and the next model (usually a free one)
  answers. Free models are never stopped.
- Crossing the alert line, and reaching the limit, each send the owner one notice per budget per month.
- **Free-only mode** (`[budget] free_only` in `config.toml`, or the toggle on the tab): only models priced 0
  are used; others are skipped with `free-only mode`. Unpriced models count as paid. Once flipped on the
  tab, the choice is kept in `data/<env>/state/budget.json` and wins over the config value.
- Eval runs go through the same gate; their ledger rows are labelled `eval:` and reported separately.

There are no automatic purchases or plan changes. Paid providers are never activated without the owner.

## Providers registered on 2026-12-06

From the specs (the UI controls review on 2026-12-05 saw 8 providers in `/api/ai/provider-health`; the
budgets spec lists which are free and which have credits):

| Provider | Kind | Status |
|---|---|---|
| NVIDIA (`nvidia`) | openai-compatible, `https://integrate.api.nvidia.com/v1` | **In use.** Free trial credits; its models are priced 0. Chat models: Nemotron 3 Ultra, Mistral Large 4, Kimi K3.1 Pro, Laguna XS 2.1, Nemotron 3.5 VL (vision). Also speech and vision media. Cosmos AI video returns 404 for this key. |
| Groq | openai-compatible | **In use**, free tier. Rate-limits long team prompts (tokens per minute); fine as an early rung with fallback. |
| Cloudflare Workers AI | openai-compatible | **In use**, free. Rejects some real job requests with HTTP 400 (see [known-issues.md](known-issues.md)). |
| Anthropic (`anthropic`) | anthropic | Registered (seeded with Claude Opus 5.5). **No key stored**, so unusable. |
| OpenAI | openai-compatible | Registered, paid. **No credits.** |
| OpenRouter | openai-compatible | Registered, paid. **No credits.** |
| Moonshot | openai-compatible | Registered, paid. **No credits.** |
| ElevenLabs (`elevenlabs`) | elevenlabs | **In use** for speech: primary TTS, each member's voice checked live on 2026-12-05. NVIDIA Magpie is the fallback. |

Not in the registry but used by the voice: Gemini Live (`gemini_api_key`) and Groq Whisper
(`groq_api_key`), both present per the voice spec.

Media capabilities (from `GET /api/ai/capabilities`, verified 2026-11-29): TTS, ASR, image understanding,
video understanding and template video work; voice cloning needs a request to NVIDIA; AI video generation
is unavailable (404); avatar animation needs a local GPU. There is no AI image generation provider.

### Product videos (2026-12-09)

Every product video is first made free: NVIDIA image-to-video when its probe passes (on this key it
does not: the key lists no video function), otherwise the **motion edit**, which cuts the product's
own photos as a lookbook (garments) or a flat-lay (everything else) with ffmpeg only, labelled
"Edited from product photos (not AI footage)".

Higgsfield is the one paid provider and has no free credit. Set it up by storing both keys:

```
python run.py --set-secret higgsfield_key_id
python run.py --set-secret higgsfield_key_secret
```

Then, after each free video, a Telegram card shows the Higgsfield plan (photo, prompt and seconds per
clip, 720p) priced by Higgsfield's own `/estimate`, with Approve / Use free edit / Cancel. Nothing is
submitted before Approve. A 403 (empty balance) is never retried: the free edit stands, he is told in
one line, and `higgsfield-health.json` in the state folder marks it out of credit until he says
"Higgsfield topped up" (or taps "I topped it up" on AI Control Center > Capabilities, or stores a
different key). The autopilot never spends: its videos are free, and a card only waits for his tap.

## Checking health and usage

- **Provider health** (`GET /api/ai/provider-health`, Command Center card): per provider, cooling models and
  the last error (for example "no credits" after an insufficient-quota error). Replayed from the ledger
  with the breaker settings; eval rows are ignored.
- **Usage & Cost** and **Health** tabs (`GET /api/ai/usage`): today by employee and model, model health, the last attempts and
  month-to-date spend per budget scope.
