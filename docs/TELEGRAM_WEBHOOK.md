# Telegram Webhook Integration (Deployable Example)

This document describes the deployable FastAPI webhook example at `examples/telegram_webhook_example.py`.

## Why webhook vs long-polling

- **Long-polling (current Jarvis default)**: outbound connection, works behind home NAT, one connection per bot token.
- **Webhook**: Telegram POSTs to your public HTTPS endpoint. Requires a public IP/domain with valid TLS and port 443/80/88/8443. You must manage the reverse proxy and HTTPS termination.

They are mutually exclusive per bot token. Do not run both.

## Prerequisites

1. A bot token from `@BotFather`.
2. A public HTTPS URL (e.g., `https://bot.example.com`).
3. A strong secret token (32+ random characters):
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
4. A reverse proxy (nginx, Caddy, Traefik) terminating HTTPS and forwarding to `127.0.0.1:8080`.

## Configuration

Add to `.env` (git-ignored):

```ini
# Required for webhook mode
AOS_TELEGRAM_WEBHOOK_URL=https://bot.example.com
AOS_TELEGRAM_WEBHOOK_SECRET=your-32-char-secret-here

# The bot token itself is a secret. Store it in the OS credential store:
#   python run.py --set-secret telegram_token
# Or for quick local testing only (not for production):
#   export AOS_TELEGRAM_TOKEN=123:ABC
```

Environment variables use the `AOS_` prefix. The example also loads `.env` from the repository root via `python-dotenv`.

## Quick local test (ngrok / cloudflared)

```bash
# 1. Start the tunnel
cloudflared tunnel --url http://127.0.0.1:8080
# → gives you https://random-abc.trycloudflare.com

# 2. Set the webhook URL + secret in .env
# 3. Run the example
uvicorn examples.telegram_webhook_example:app --host 127.0.0.1 --port 8080
```

## Registering the webhook with Telegram

The example registers the webhook on startup. If you prefer to do it manually:

```bash
curl -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://bot.example.com/telegram","secret_token":"your-secret","allowed_updates":["message","callback_query"]}'
```

Verify:
```bash
curl "https://api.telegram.org/bot<TOKEN>/getWebhookInfo"
```

## Security

- The endpoint validates `X-Telegram-Bot-Api-Secret-Token` header via constant-time comparison.
- Maximum request body: 1 MB.
- Returns 404 for invalid secret (does not reveal path existence).
- Never puts the bot token in the URL path.

## Production hardening (required)

| Concern | Mitigation |
|---------|------------|
| Telegram retries on non-2xx | Persist/dedupe `update_id` **before** returning 200. The example uses an in-memory queue only. |
| Replay attacks | Store processed `update_id` with TTL (Redis, SQLite, file). |
| Rate limits | Add per-chat/IP rate limiting at the reverse proxy or middleware. |
| Secret rotation | Generate a new secret, update `.env` and Telegram (`setWebhook`), reload the app. |
| Observability | Log every update_id, chat_id, latency. Export metrics. |
| TLS | Reverse proxy must enforce HTTPS. Telegram rejects HTTP webhooks. |

## Integrating with Jarvis intake

The `echo` handler is a placeholder. To route updates into the existing Jarvis intake:

1. Import `Intake` and `PENDING_FOR` from `aos.app.intake.router`.
2. In the handler, call `intake.receive(text, user_id, "telegram")`.
3. The response flows back through `TelegramChannel.send` (long-polling) or you can `send_message` directly from the handler.

Do not share the `Application` instance between polling and webhook modes.

## Running in a container

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir -e .
COPY . .
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["uvicorn", "examples.telegram_webhook_example:app", "--host", "0.0.0.0", "--port", "8080"]
```

Set `AOS_TELEGRAM_WEBHOOK_URL`, `AOS_TELEGRAM_WEBHOOK_SECRET`, and the token via the platform secret store.

## Files

- `examples/telegram_webhook_example.py` — deployable FastAPI app
- `tests/unit/test_telegram_webhook.py` — contract tests (no network)
- This document

## Troubleshooting

| Symptom | Check |
|---------|-------|
| 404 on `/telegram` | Secret mismatch or wrong path. Verify `AOS_TELEGRAM_WEBHOOK_SECRET` matches what you sent to `setWebhook`. |
| Telegram retries / `last_error_date` | App took > 5 s to respond. Ensure queue put is fast and processing is async. |
| `error_code: 400` from `setWebhook` | URL must be HTTPS, port 443/80/88/8443, valid cert. Self-signed certs fail. |
| `error_code: 401` | Bot token invalid or revoked. |
| No updates received | Another process (the Jarvis service) is polling the same token. Stop it. |