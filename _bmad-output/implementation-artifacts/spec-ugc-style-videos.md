---
title: Product videos in the style of the owner's UGC samples (free first)
status: approved
date: 2026-12-09
---

# Product videos like the owner's UGC samples

## Why

The owner sent 7 sample videos (in `C:\Users\laxmi\Downloads`: Black-And-Cream-Rayon-Tunic…, White-Jaipuri…,
White-Leaf-Print-Cotton-Co-Ord…, Grey-Poly-Crepe…, and others). He wants videos like these for GHUMR and Bazaar.
He chose two styles:

- **Lookbook.** A model in the garment. The video goes from the full look to close-ups of the neckline, the
  print and embroidery, and the sleeve and cuff. Then comes a turn or a walk, and the logo end card.
  It runs 8–23 s, vertical, with cuts every 0.8–2 s and small camera moves on each shot.
- **Flat-lay.** The folded garment or product sits on a styled surface. A slow pan and push-in move across
  the print, the buttons and the colours. This style also suits Bazaar's home and lifestyle products.

His rule: **use only free credit.** When the free credit runs out, Jarvis switches to free methods on its
own. Spending is approved on Telegram: the plan and its cost go on the card, and nothing paid is generated
until he taps Approve.

## What was checked on 2026-12-09

- The NVIDIA key lists 139 functions, and **none of them generate video**. `cosmos3-nano` answers 404 for
  image2video too. So the current `nvidia_cosmos.py` (text2video, dormant) cannot be used.
- The Higgsfield API has **no documented free credit**. It is pay-as-you-go: you top up a balance in USD.
  The facts that matter here:
  - Base URL is `https://api.higgsfield.ai`.
  - Authentication is the header `Authorization: Key <key_id>:<key_secret>`.
  - Image-to-video is `POST /bytedance/seedance-2.5/image-to-video` with
    `{image_url, prompt, duration 4-30, resolution 480p|720p|1080p, generate_audio}`. The framing follows
    the image, and `additionalProperties` is false.
  - A submission answers `{status, request_id, status_url}`. Poll `status_url`, starting every 2 s and
    backing off to 10 s, until it says `completed`. The finished video is at `video.url`. The terminal
    statuses are `failed`, `nsfw` and `canceled`.
  - Outputs are kept for 7 days, so the file must be copied locally.
  - Local images are uploaded in two steps. First `POST /files/generate-upload-url {content_type}`, which
    answers `{upload_url, public_url, upload_headers}`. Then `PUT` the file to `upload_url` with those
    headers.
  - The cost estimate is `POST /estimate/<endpoint-id>` with the same body; it answers `{"usd": "0.094"}`.
  - An empty balance answers **HTTP 403** ("Insufficient balance").
  - A full queue answers `429 account_queue_full` with `Retry-After`.
  - An `Idempotency-Key` header is supported.
  - Sources: docs.higgsfield.ai/docs/models/seedance-2-5/image-to-video.md, /docs/concepts/requests.md,
    /docs/concepts/file-uploads.md, /docs/concepts/errors.md and /docs/concepts/billing-and-retention.md.

## What to build

### 1. A free "motion edit" renderer (the default; it always works)

A new local renderer makes both styles from the product's own photos with ffmpeg only. It costs nothing
and needs no AI. It must look clearly better than today's slideshow, so the owner can *see* the
difference.

- **Lookbook recipe.**
  - Open on the full look with a slow push-in (about 1.5 s).
  - Then 3–5 punch-in close-ups, cropped from the same photo and the other product photos: neckline and
    yoke, print or embroidery, sleeve and cuff, hem.
  - Between the close-ups, cut back to wider frames from the other photos; this stands in for "a turn or
    a walk".
  - Each shot gets a small move: push, pull, pan or a slight rotate-zoom. Some cuts get a quick flash,
    whip or zoom transition.
  - A short caption on a few beats (product name, one feature, price). End on the brand end card with
    the logo.
  - 9:16, 1080×1920, 30 fps, 12–18 s.
- **Flat-lay recipe.**
  - A slow diagonal pan across a tight crop of the fabric or product, then a push-in on a detail, then
    a pull-out to the whole item. Repeat across the photos.
  - Captions and end card as above, 10–15 s.
- **Choosing the crops.**
  - Product photos vary. Some show a plain model; some are catalogue collages with inset close-ups and
    text, like GHUMR "Karishma".
  - Use the existing vision provider when it is available to find the person and the detail regions.
  - Otherwise use fixed heuristics on a person-shaped frame: neckline about 12–35 % from the top,
    centred; print about 35–60 %; sleeve on the side; hem about 70–90 %.
  - Never upscale a crop past about 1.6× its source pixels.
  - Never fill a frame with letterbox black. Use a blurred fill of the same photo.
- **Music.** If `[studio] music_folder` is set and has files, use one track per video, faded in and out.
  Otherwise the video is silent. Do not download music.
- Mark it honestly: generator `"motion-edit"`, badge "Edited from product photos (not AI footage)". This
  goes next to the existing template badge.
- Reuse what exists: `ffmpeg_editor.py`, `ffmpeg_tools.py`, `compositor.py`, the brand kit, the end card
  and the logo. Keep each module under 500 lines and split into new files where needed.

### 2. The Higgsfield provider (optional, paid only after explicit approval)

- `src/aos/adapters/media/higgsfield.py` implements the `VideoGenerator` port with Seedance 2.5
  image-to-video. It uploads each still, submits, polls and downloads the mp4 into the media folder.
- It is `available` only when the keyring (service `aos`) holds both `higgsfield_key_id` and
  `higgsfield_key_secret`. Never log, print or store the key. Scrub it from errors as the Cosmos adapter
  does.
- **The cost gate.**
  - Before generating, Jarvis builds the clip plan: which photo, which prompt and how many seconds for
    each clip, at 720p by default.
  - It prices each clip with `/estimate`, adds them up, and sends the Telegram card: "Higgsfield: N clips,
    ~$X. Approve / Use free edit / Cancel".
  - Nothing is submitted until he taps Approve. **Use free edit** renders the motion edit instead.
  - Reuse the approval machinery from the social publishing spec: an approval bound to the plan digest,
    single use, from the owner only.
- **Running out of credit.** On HTTP 403 "Insufficient balance", stop that video. Render the free motion
  edit from the same plan, tell him on Telegram in one line ("Higgsfield credit is used up; made the free
  edit instead"), and mark Higgsfield as `out_of_credit` in its health file. After that, skip the
  Higgsfield cost card and go straight to the free edit until he says "Higgsfield topped up" or reconnects
  it in Settings.
- **Never top up and never retry a 403.** On 429, wait for `Retry-After` and allow at most 3 tries.
  `failed` and `nsfw` cost nothing; fall back to the free edit for that clip.
- Clips are joined and finished by the existing `VideoEditor.finish`: captions, logo, end card, music.
  Generator `"higgsfield-seedance"`, badge "AI footage (Higgsfield Seedance)".
- **Prompts.**
  - Lookbook: a slow turn, a gentle walk towards the camera, and a hand touching the print. The camera is
    static or slowly pushes in. Lighting is natural. Stress "same garment, exact print and colours".
  - Flat-lay: a hand slides over the fabric while the camera slowly pans.
  - Keep the prompts in a module next to the adapter.

### 3. NVIDIA image-to-video (dormant)

Update `nvidia_cosmos.py` to send `model_mode: "image2video"` with `input_reference`, a base64 data URI of
the still, and `resolution: "720_9_16"`. Do not send `seed`; it returns 422. Keep the live probe that turns
it on only when it answers. No other change: on this key it stays off.

### 4. Choosing and wiring the provider

- **The provider order for each video.**
  1. Higgsfield, when it is available, not `out_of_credit`, and the owner approved the cost.
  2. NVIDIA image-to-video, when its probe passes (free).
  3. The motion edit.
- The Content Studio Create Video wizard gets a **Style** choice (Lookbook / Flat-lay, defaulting from the
  product: garments → Lookbook, non-apparel Bazaar products → Flat-lay). It also shows which engine will
  be used, with its cost: "Free edit · ₹0" or "Higgsfield · ~$X, needs your OK on Telegram".
- The Telegram video request ("make a reel for …") and the 3-days-a-week autopilot use the same path. The
  autopilot **never** spends: it always uses free engines, and Higgsfield only after a Telegram Approve.
- Settings → Social accounts (or the AI page, wherever the media providers are listed) shows Higgsfield:
  "connected / out of credit / not set up". Setting it up means adding two keys to the keyring. No UI
  entry of secrets is needed; document the command.

## Not in scope

- The creator try-on style (tee → kurti, "perfectly fits" captions). The owner did not choose it.
- Buying credit, or any provider other than Higgsfield and NVIDIA.
- Talking presenters or voiceover changes.

## Verify

- `ruff`, `mypy` and the existing pytest and vitest suites pass. Add tests only for the cost gate (nothing
  is submitted without approval, and a 403 falls back to the free edit, uses no retries and sets
  `out_of_credit`). Use a fake HTTP exchange; no live Higgsfield call in tests.
- **Render real samples locally** with the motion edit, no spend:
  - 2 GHUMR products (the Karishma ajrakh kurta set at
    https://ghumr.in/product/cotton-ajrakh-print-kurta-set-in-6-colours, and one plain model photo)
    in Lookbook.
  - 1 Bazaar product in Flat-lay.
  - Extract an 8-frame strip from each, compare with the samples' strips (same method:
    `fps=8/duration, tile=8x1`), and fix anything that looks like a plain slideshow: static frames,
    black bars, blurry over-zoom, captions covering the face.
- Do not restart the live service. The owner's own agent restarts it after review.
