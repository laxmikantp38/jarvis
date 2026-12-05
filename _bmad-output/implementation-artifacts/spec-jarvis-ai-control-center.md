---
title: 'Jarvis AI Control Center: providers, models, keys and per-employee model lists with fallback'
type: 'feature'
created: '2026-11-28'
status: 'done'
baseline_commit: '1a3a235ca5df25e7bda421449ca956cb3e4eb621'
baseline_tree: '0d2c762b326ff1077f3358fe4c4ba963131597a3' # working-tree snapshot (repo had uncommitted work); diff against this
route: 'dispatch'
review_loop_iteration: 0
context:
  - 'D:\projects\jarvis\_bmad-output\planning-artifacts\virtual-company\AUDIT-AND-PLAN.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Jarvis (repo `D:\projects\jarvis`) has one global model in `config.toml` and keys set only by command line. The owner wants a settings screen to add providers, models and keys from several vendors, and every feature to take its model from there.

**Approach:** A registry of providers, models and per-employee model lists stored in SQLite, edited on a new **AI Control Center** page (`/ai`). Keys go to the OS keychain, write-only from the UI. Each employee's turn walks its ordered model list (primary then fallbacks) on every call, so edits apply without restart. Media services (OpenAI images/voice, fal video) are providers on the same screen and their keys reach the existing media code.

## Boundaries & Constraints

**Always:**
- Provider kinds: `openai-compatible` (base URL + key; chat via `{base}/chat/completions`, listing via `{base}/models`), `anthropic` (key; reuse `ClaudeProvider`), `fal` (key only; media, no chat models). Generalise `adapters/model/nvidia.py` into an OpenAI-compatible adapter; send `chat_template_kwargs` only when the base URL host ends in `nvidia.com`.
- A provider stores a `secret_name`. Seeded providers reuse today's names (`nvidia_api_key`, `anthropic_api_key`, `openai_api_key`, `fal_key`) so existing keys and `secret()` (env var first, then keychain) keep working. New providers default to `<key>_api_key`.
- Keys are never rendered, logged or stored in the DB: the page shows only "stored" or "missing". Saving calls `KeyringSecretStore.set`, registers the value for log redaction, then runs the existing `refresh()` so media makers pick it up. "Forget key" deletes it from the keychain; removing a provider never deletes a key.
- Models carry capability tags (`chat`, `vision`, `image`, `video`, `tts`, `stt`, `embed`) and optional USD prices per 1M input/output tokens (stored now, used by the usage spec).
- Each employee (roster key) has an ordered list of up to 4 enabled `chat` models. On `ModelUnavailable` (including a missing key) try the next; the first success wins; if all fail, re-raise the last error naming every model tried. An employee with an empty list uses the global `[model]` provider and model exactly as today.
- First start with empty tables seeds the providers above, the NVIDIA models and assignments from AUDIT-AND-PLAN.md §5 (chief: ultra then mistral-large-4; engineer: kimi-k3.1-pro, laguna-xs-2.1, ultra; qa: ultra, kimi; manager and producer: mistral-large-4, ultra), `claude-opus-5-5` for anthropic, and today's media models (openai `gpt-image-1` image, `gpt-4o-mini-tts` tts, `gpt-4o-mini-transcribe` stt; fal `fal-ai/kling-video/v2.6/pro/image-to-video` video, `fal-ai/nano-banana/edit` image). It never seeds again once a provider exists.
- Every POST under `/ai` rejects a request whose `Origin` (or, if absent, `Referer`) is not this interface's own host, with 403.
- Schema change is one additive Alembic migration `0010`; back up `data/live/aos.db` before applying it live.
- Decision (owner, 2026-11-28): continuous run pre-approved; spec kept whole above 1,600 tokens.

**Never:**
- No usage/cost ledger or health dashboard (next spec), no React app (Phase 4), no media-model switching per feature (UGC phase): media code keeps its current models and only its keys come via the registry.
- No new runtime dependency, no git commits, no secrets in files.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Add provider | form: name "OpenRouter", kind openai-compatible, base URL, key | provider row; key in keychain; page shows "stored" | invalid URL or duplicate key → form error, nothing saved |
| Test connection | provider with key | lists model ids (openai-compatible, anthropic); fal says "key stored, no listing" | HTTP error → message with status; never echoes the key |
| Fallback | engineer list [kimi, laguna, ultra]; kimi 503 | laguna answers | all fail → last error naming each model |
| Missing key | rung's provider has no key | rung skipped as unavailable | all skipped → "no model key is stored yet" |
| Edit live | owner changes qa's primary | next qa turn uses it, no restart | N/A |
| Cross-site POST | Origin `http://evil.example` | 403, nothing changed | N/A |

</frozen-after-approval>

## Code Map

- `src/aos/adapters/model/nvidia.py` -- becomes the OpenAI-compatible adapter (keep `NvidiaProvider` name importable); tool-name mapping and block translation stay.
- `src/aos/adapters/model/claude.py` -- `ClaudeProvider` reused for `anthropic`.
- `src/aos/entrypoints/service/team_wiring.py` -- `secret()`, `LazyModel`, `model_talk`, `refresh()`, `build_team` (Wiring ~264), key-name constants. Ladder wiring goes here.
- `src/aos/app/team/team.py` -- `Wiring.talk`, `_fresh_agent`, chat agents at `talk()`; add per-member talk (`Wiring.talk_for`).
- `src/aos/adapters/system/keyring_secrets.py` -- `set`, `get`, `delete`; `common/logging_setup.register_secret`.
- `src/aos/adapters/persistence/sqlite/models.py`, `studio_repository.py` (pattern), `migrations/versions/0009_team_and_marketing.py` (style) -- new tables `ai_provider`, `ai_model`, `ai_assignment`.
- `src/aos/entrypoints/api/app.py` (`register_*` at ~213), `render.py` (`GROUPS` nav: add "AI Control Center" `/ai` under System), `agent_pages.py` (form-post pattern) -- new `ai_pages.py`.
- `src/aos/entrypoints/service/wiring.py` -- `Runtime`; expose the registry service.
- `src/aos/domain/team/members.py` -- roster keys for the assignment form.

## Tasks & Acceptance

**Execution:**
- [x] `src/aos/domain/ai/registry.py` -- `Provider`, `ModelEntry`, `Capability`, kinds -- domain.
- [x] `ports/persistence/ai.py`, `adapters/persistence/sqlite/ai_repository.py`, `models.py`, `migrations/versions/0010_ai_registry.py` -- storage.
- [x] `src/aos/app/ai/registry.py` -- service: seed, CRUD, assignments (validation: chat-capable, enabled, max 4), test-connection via an injected prober -- application.
- [x] `src/aos/app/ai/ladder.py` -- `ModelLadder` per member: reads the list each call, builds/caches adapters by (provider, model, key), falls back on `ModelUnavailable` -- the router.
- [x] `adapters/model/nvidia.py` (+ `adapters/model/probe.py` for listing) -- generalised adapter and connection test.
- [x] `team.py`, `team_wiring.py`, `wiring.py` -- wire ladders; startup seeding.
- [x] `entrypoints/api/ai_pages.py`, `app.py`, `render.py` -- the page: Providers (add/edit, key set/forget, test), Models (add with ids from the last test as a datalist, tags, prices, enable/disable, remove), Employees (ordered lists); origin guard on POSTs.
- [x] `tests/unit/test_model_ladder.py`, `tests/unit/test_ai_origin_guard.py` -- I/O matrix rows for fallback, missing key and cross-site POST.

**Acceptance Criteria:**
- Given the live service restarted, when `/ai` opens, then the seeded providers, NVIDIA models and five employee lists appear, NVIDIA shows "stored", and no key text appears anywhere in the HTML.
- Given a real turn per employee through `python -m aos.entrypoints.cli say "@<name> reply with one line"`, then each answers from its assigned NVIDIA model.
- Given the owner saves an OpenAI key on `/ai`, then the studio's image/voice providers see it after the refresh without restart.

## Verification

**Commands:**
- `bash scripts/gate.sh` (in `D:\projects\jarvis`) -- expected: all green, 290+ tests.
- Live: restart service; `GET /ai` 200; a cross-site POST returns 403; CLI `say` per employee answers.

**Manual checks:**
- Screenshot `/ai` at 1920×1080 in the HUD theme.

## Implementation Notes

- Built by the builder agent; review patches applied by the same agent; live restart, migration 0010 and live checks done in the main session (the builder's restart was refused by the sandbox).
- Extra to spec (owner request mid-build): the assistant's display name moved from config.toml to `AOS_AGENT_NAME` in a git-ignored `.env` (settings read `.env`; `.env.example` holds a neutral placeholder; naming test reads the setting).
- Live verification: migration 0010 applied (backup `backups/pre-0010/aos.db`); providers/models/five lists seeded from the existing NVIDIA setup; `/ai` 200 with no key text; the NVIDIA card shows the key comes from `NVIDIA_API_KEY` (env); cross-site and DNS-rebinding POSTs return 403; one live turn per employee answered (Dev on Kimi, slow: ~3.5 min for one line).
- Gate: ruff, format, mypy, ~330 tests green.

## Review Triage Log

Three layers ran (blind hunter, edge-case hunter, verification gap); 47 findings, grouped:
- high: origin guard trusted the Host header (DNS rebinding) - patched (fixed loopback allowlist + configured port).
- high: any keychain name accepted / duplicates across providers / secret_name editable (could read or overwrite telegram/meta/youtube tokens, or env vars like PATH) - patched (suffix rule, reserved names, unique, fixed after creation).
- medium: blocking probe and keychain calls on the event loop - patched (threadpool); non-AiError exceptions gave 500 - patched.
- medium: env-var keys made Store/Forget key no-ops while showing "stored" - patched (source shown, set/forget refuse with a reason).
- medium: probe truncated before redacting (key prefix could leak); raw connection errors and non-list JSON gave 500 - patched.
- medium: malformed reply / raw connection error escaped as non-ModelUnavailable so no fallback - patched in the adapter.
- medium: NVIDIA-only parameters sent to every OpenAI-compatible host (OpenAI reasoning models reject them) - patched.
- medium: disabled assigned model dropped on save; all-disabled list silently global; disabled provider accepted - patched.
- medium: new key never reached the global fallback until restart; stale --set-secret message - patched (LazyModel.reset on key change).
- low: nan/inf prices - patched; no confirmation on destructive forms - patched; layout (stacked row buttons, overflowing selects, overflowing env pill) - patched.
- verification gaps (Team talk_for routing, adapter choice, request bodies, SQLite contract for the AI tables, form field mapping, no key in HTML, set_ladder rules) - patched with tests.
- deferred: seed is NVIDIA-only (breaks a Claude-only install); office "ready" ignores per-member lists; cross-provider mid-turn fallback (unverified); slow failover timing.
- rejected (low, rare, or cosmetic): seed re-runs after every provider is removed; non-transactional seed; adapter cache never evicted; no DB constraints/indexes and default-vs-server_default drift; provider saved when the keyring write fails; probe "0 models" counted as success; Anthropic listing first page only; unused has_list; hand-rebuilt dataclass; double register_secret; suggestions not tied to the provider.

