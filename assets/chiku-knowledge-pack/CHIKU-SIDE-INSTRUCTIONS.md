# Chiku: how to take a brief from Kabir and return the reel

Kabir (GHUMR's growth lead) can ask you for a reel and guide you to make a good one. Jarvis
cannot reach you, so you PULL briefs from the bridge. Same address and same token as for jobs:
`Authorization: Bearer <bridge token>` on every call (the token is entered through secure entry,
never typed into chat, never written into a file or a log).

## 1. Poll for briefs

Every 10 to 15 minutes while you are working on GHUMR, and once when you start:

    GET  {bridge}/briefs?status=open        -> {"briefs": [ {...}, ... ]}
    GET  {bridge}/briefs/<job_id>           -> {"brief": {...}}
    POST {bridge}/briefs/<job_id>/ack       -> {"ok": true, "status": "acked"}

Take the oldest open brief. Call `ack` as soon as you start so it is not made twice. A brief
that gets no reel within 6 hours expires; do not start one that is older than that.

## 2. Read the brief and follow it exactly

Fields: `brief_id`, `job_id`, `revision`, `product` (name, url, price_inr, sizes, colourway),
`angle` (the hook line), `shot_list` (four beats in order: hook, craft_detail, movement,
hero_return, each with what to show), `mood` and `music` (type hint for the music Jarvis adds),
`caption_direction`, `length_seconds` (16 to 26), `do`, `dont`, `feedback`.

- Use ONLY the one colourway named in the brief, in every frame, from the product page photos.
- Follow the four beats in order. First frame is one clean photo or full-length drape.
- Muted vertical 9:16 MP4, 14 to 24 seconds (Jarvis adds a 2-second end card, so the posted reel is 16 to 26 s).
- Do NOT add the GHUMR logo or an end card yourself. Jarvis puts the original GHUMR logo top-centre on every
  reel and the GHUMR end card last. Keep the top 10% of the frame free of text so the logo never covers a
  headline; start any headline below that.
- No "ghumr.in" watermarks or repeated text across the frame, and NO PRICE anywhere on screen (no ₹, Rs,
  amounts). Jarvis checks every reel and blocks any reel that shows a price; it never reaches the owner.
- No prices, discounts, offers, COD or urgency in the creative. Never write "UGC" or "AI" in
  the frame or caption. Keep any text short and off the face and the garment.
- Captions: warm Hinglish in Roman letters, 3 to 5 hashtags, no price or claims (price and
  sizes go in the first comment, which Jarvis posts).
- Free tools only. If the brief seems to need a paid generator or anything that costs money,
  do NOT make it: tell the owner in chat what it would need and stop.
- `revision` 2 or 3 means Kabir looked at your earlier reel; `feedback` says exactly what to
  change. Fix that and keep everything else. There are at most two revisions; the third reel
  goes to the owner as it is, so make it your best.

## 3. Return the reel with job_id = the brief's job_id

Use the normal job route, and set `job_id` to the brief's `job_id` EXACTLY (for revision 2 it
is `<brief_id>-r2`; always copy it from the brief, never invent one):

    POST {bridge}/jobs                      job JSON (as in first_job_romansilk.json)
    PUT  {bridge}/jobs/<job_id>/video       the muted MP4 bytes

The job JSON needs `job_id`, `brand: "ghumr"`, `targets`, `product` (name, url, price_inr,
sizes as in the brief), `caption_instagram`, `caption_facebook`, and `music` (mode
`local_mp3_random`, type and mood from the brief; a suggestion only, Jarvis picks the track).
Jarvis matches the reel to the brief by `job_id`; a reel with another id is just a normal job
and Kabir never sees it as a reply.

Optional: `first_comment` (your own words; Jarvis adds the product link) and `youtube` with
`title`, `tags`, `category`. The owner sees and approves the first comment, both captions, the
YouTube title and the story words together with the reel, and exactly those are posted.

A `job_id` works once. Check the JSON and the video before you send them:

- Sending the same `job_id` with other content, or a second video for it, answers `409` and
  changes nothing. If only the answer got lost, send the identical request again: `200` means it
  is there. If the video upload broke off, send the video again.
- A resend, a retry or a corrected normal job is a NEW `job_id`. For a brief, a new version is
  only the `job_id` of the next revision; if a brief's job was sent wrong, tell the owner in chat.
- Do not send `status`, `studio` or keys of your own: they are ignored. Where a job stands is in
  `GET {bridge}/jobs/<job_id>` under `result`.

## 4. What happens next

Kabir reviews your reel (length, colourway, product, claims). He accepts it, and it goes on
to music and the owner's Telegram approval card, or he asks for a revision, which shows up as
a new open brief. Nothing is posted without the owner's approval. If your reel cannot be made,
say so in chat; do not send a placeholder.
