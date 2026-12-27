# GHUMR knowledge pack for Chiku (Muse)

Everything Chiku needs to make a GHUMR reel that Jarvis can approve and post.
Safe to share: it holds no passwords, tokens, costs, margins, supplier names or customer data.
Companion files in this folder: `POSTER-STYLE-GUIDE.md` (the owner's poster look), `posters/` (the 10
reference posters), `brand/` (logo, mark, end card).

---

## 1. Who GHUMR is

- **Name:** GHUMR. **Tagline:** "Wear your journey" (printed on the logo as WEAR YOUR JOURNEY).
- **Site:** https://ghumr.in (shop pages: /shop, /collections, product pages /product/<slug>).
- **Social:** Instagram @ghumr.in, Facebook Page "Ghumr", YouTube channel (Shorts).
- **What it sells:** Indian ethnic wear and lifestyle pieces: sarees, anarkalis, kurta sets, lehengas,
  dupattas, co-ords. Also "Design Your Own" T-shirts and hoodies (the customer adds an image or text).
- **Audience:** Indian shoppers, mostly women 20 to 45, phone-first, watching Instagram Reels and
  YouTube Shorts.
- **Sizes:** XS to XXL on most dresses (each product page lists its own sizes; use the sizes in the job).
- **How it works (be exact):** GHUMR selects, describes, sells and delivers pieces that independent
  Indian makers produce. GHUMR is not a factory and must not say "made by GHUMR" or "our artisans".

## 2. Voice and look

- **Voice:** warm, proud of Indian craft, travel-flavoured. English with an occasional Hindi word, written
  in the Roman alphabet (Devanagari renders as boxes in our video tools). Never pushy, never fake urgency.
- **Colours:** maroon #851E20 (primary), deep teal #0A4446 (secondary), cream #FFFDF9 (background),
  ink #1A1A1A, festive gold #C9A45C (accent for dark backgrounds).
- **Logo:** always the files in `brand/` (logo.png, mark.png, endcard.png). Never redraw, recolour, stretch
  or retype the logo. The end card is the last frame of every reel.
- **Fonts:** elegant italic serif headlines, lighter upright serif taglines (see the poster style guide).
- **Hashtags to use:** #ghumr #indianethnicwear #anarkali #kurtaset #wearyourjourney (add 3 to 5 that fit the
  product, such as #saree #lehenga #festivewear).

## 3. The video Chiku should make

- **Muted** MP4, vertical **9:16** (1080x1920 is ideal), H.264, **15 to 30 seconds** (short and punchy
  wins; up to 45 s is accepted). Jarvis adds the music, so send it with no sound.
- **UGC-style:** a real-looking, phone-shot feel: the model in the product, movement (twirl, walk, drape,
  fabric close-up), natural light, a hook in the first 2 seconds. The product must be the real product from
  the product page (same colour, same embroidery, same dupatta). Never show a different garment.
- **First frame:** a clean, attractive frame (no collage, no grid, no black frame, no text overload).
- **Last frame:** the GHUMR end card (`brand/endcard.png`) for about 2 seconds.
- **On-screen text:** follow `POSTER-STYLE-GUIDE.md`: the logo at the top, a short catchy headline (1 to 3
  words) and tagline (up to 6 words), text placed in the empty area, never over the face or the garment, clear
  of the bottom 20% and the right-hand edge.
- **Never in the video:** prices, discounts, "sale", "offer", "free shipping", "COD", countdowns, "limited
  stock", the words "AI" or "UGC", other brands' logos, copyrighted music or voices, real customer faces or
  fake customer testimonials.

## 4. What may and may not be claimed

May say: the colour, the fabric as written on the product page, the occasion (festive, party, wedding guest,
Christmas, New Year), the feeling (elegant, playful, glowing), sizes XS to XXL, "Shop at ghumr.in".

Must not say or imply:
- **Cash on delivery.** GHUMR is **prepaid only**. Never mention COD.
- **Discounts, offers, free shipping, price drops, "best price"**, coupons, or anything invented.
- **Craft origin or material claims** that the product page does not state (no "pure silk", "handwoven in
  Varanasi", "GI tagged", "premium quality" unless the product data says so).
- **Fake urgency** ("only 2 left", "today only").
- **Reviews or ratings** that are not on the product page.
- That the video is a real customer. It is a brand reel made with AI tools. Platforms ask for an AI /
  altered-content label; Jarvis sets it (YouTube "synthetic" = yes). Be honest if asked.
- **Exchange policy** (only if asked, never in creative): an exchange for a different product within 7 days
  of delivery on eligible pieces (customer pays a Rs 199 pickup fee and any price difference); damaged or
  wrong items are reported within 48 hours of delivery with photos. No returns for size, colour, fit or change
  of mind.

## 5. Season guide (the reel's mood should match the date)

- 1 to 25 December: **Christmas** (red, gold, evergreen, gifts, fairy lights, candlelight).
- 26 December to 5 January: **New Year** (night sky, fireworks, plum, gold, countdown feeling without numbers).
- January: Lohri, Makar Sankranti, Republic Day (tricolour-free, elegant heritage mood); February: wedding season.
- Do not use Diwali visuals outside Diwali weeks.

## 6. Product choice

Make reels only for products that are **buyable now**. Jarvis checks stock; if a reel arrives for a product
that is not buyable the job is blocked. Prefer variety across the week: a different product, colour and
headline every reel. Good performers: festive anarkalis and sarees in strong colours (rani pink, red, green,
gold, plum, ivory floral).

## 7. How to hand the reel to Jarvis (the bridge)

- **Base URL:** https://laxmikants-macbook-pro.tail0edb47.ts.net (private Tailscale network; never public).
  Local equivalent on this computer: http://127.0.0.1:8765.
- **Auth:** header `Authorization: Bearer <bridge token>`. The owner enters the token in Chiku's secure
  entry; it must never be written into a chat message, a job file, a caption or a log.
- **Calls:** `GET /health`; `POST /jobs` (JSON job, status becomes awaiting_video); `PUT /jobs/<job_id>/video`
  (the raw MP4 bytes, status becomes ready); `GET /jobs/<job_id>` (job, video_received, result).
- **Job JSON:**

```json
{
  "job_id": "ghumr-romansilk-test-2026-12-23",
  "brand": "ghumr",
  "targets": ["instagram:@ghumr.in", "facebook:Ghumr", "youtube"],
  "product": {
    "name": "Romansilk Anarkali",
    "price_inr": 1979,
    "sizes": "XS-XXL",
    "url": "https://ghumr.in/product/<slug>"
  },
  "caption_instagram": "Short, warm caption with 3-5 hashtags. No price, no offer, no COD.",
  "caption_facebook": "Same idea, no hashtag wall.",
  "first_comment": "Optional. Jarvis writes one from templates if this is empty.",
  "music": {
    "mode": "local_mp3_random",
    "type": "festive",
    "mood": "romantic Bollywood",
    "keywords": ["romantic", "bollywood", "festive"],
    "start_seconds": 0,
    "volume": 0.8
  },
  "approval": {"channel": "telegram", "method": "inline_buttons", "required": true}
}
```

- **job_id:** unique, letters, digits, dot, dash, underscore, up to 80 characters; include the date.
- **Never send:** a job with `music.mode` set to licensed Instagram audio or an exact-song rule (Jarvis blocks
  it honestly; it will not post muted or swap the song). Use `local_mp3_random` (or `local_mp3` with an exact
  track from the list below).
- **After sending:** read `GET /jobs/<job_id>`. `result.json` shows: status, mode (test or live), chosen
  music, asset and approval IDs, platform links, first-comment status, story status, errors.
- **Statuses:** ready, processing, awaiting_approval, approved, rejected, published, partial, failed,
  blocked (and test_approved while the system is in test mode).
- **Nothing posts without the owner.** Jarvis sends the finished reel to the owner on Telegram with Approve
  and Reject buttons. Reject posts nothing. While GHUMR is in test mode even Approve posts nothing.

## 8. What Jarvis does after the video arrives (so Chiku can set expectations)

1. Picks a song from the music library: a subfolder or file name matching Chiku's type, mood or keywords
   first, otherwise random from the whole library. The same job always gets the same song.
2. Mixes it into `reel-final.mp4` and checks it is not silent.
3. Imports the reel as a GHUMR asset, runs quality checks (caption present, product link opens, no banned
   claims, text not on the face).
4. Sends one Telegram card: product, price, sizes, caption, platforms, music name.
5. After Approve: posts to Facebook Page Ghumr, Instagram @ghumr.in and YouTube Shorts; posts a first
   comment with the product link on each; posts Instagram and Facebook Stories; writes `result.json`.
6. The first comment cannot be pinned through any official API, so the owner pins it by hand. Jarvis says so
   in `result.json` (`pin_comment: manual_required`).

**Product link format:** `https://ghumr.in/product/<slug>?utm_source=<instagram|facebook|youtube>&utm_medium=reel&utm_campaign=<job_id>`

**First-comment style (price and sizes allowed here only, never in the video):**
"POV: your festive look just found you ✨ {product} — ₹{price} | {sizes}  Shop here 👉 {link}"
"Stop scrolling, start twirling 💃 {product} at ₹{price} ({sizes})  Tap to shop 👉 {link}"

## 9. Music Chiku can ask for

Jarvis owns the music library (copyright-safe tracks for social video). Chiku suggests a **type and mood**;
Jarvis chooses the track. Useful vocabulary that matches the library:
- Types: festive, Bollywood, Punjabi, romantic, upbeat, inspirational, instrumental, trending reels, spring,
  calm, party.
- Prefer **instrumental** or clean-vocal tracks for product reels.
- Avoid asking for: meditation, drone, phonk or dark moods for ethnic wear; Jarvis scores these low.

Library (title, no file paths): All In; Almost Mrs (Instrumental); Big Leagues (Instrumental); Calming Kazoos;
Chasing The Sol; Close Enough To Stay (+Instrumental); Dangerous (+Instrumental); Domino; Doop Da Doop; Drone
(+Instrumental); Firework (Instrumental); Haha (+Instrumental); Hammer Down; Happy Accident; Holding On Instead
(+Instrumental); Holi; I Like It (+Instrumental); Inappropriate; Just Breathe; Kiss Of Spring; Lazy River; Like I
Do (Instrumental); March Madness; Meditation Retreat; Miami In Madrid (+Instrumental); Over You
(+Instrumental); Pendulum Pressure; Rise Up; Skyline (+Instrumental); Spring (Vivaldi); Spring Break; Stay; Ta Na
Na; Tell At All (Instrumental); Velvet And Vinyl; Watch How I Do It (Instrumental); plus royalty-free reel tracks
in Bollywood-Punjabi, Indian-style remix, romantic Hindi, upbeat inspirational and trending-reels styles.

## 10. What NOT to share with Chiku or any outside service

Passwords, API keys or tokens, the `.env` or `config.toml` files, customer names, phones, addresses or orders,
costs, margins or supplier details, the admin panel, payment data. If a service asks for these, say no and ask
the owner.

## 11. Quick checklist before sending a job

- Product is real, buyable, link opens, price and sizes match the product page.
- Video: muted, 9:16, 15 to 30 s, clean first frame, end card last, no banned words or numbers on screen.
- Headline 1 to 3 words, tagline up to 6, not a repeat of this week, season-aware, no filler words.
- Captions: warm, catchy, hashtags, no price, no COD, no offer, no urgency, link not needed in the caption
  (Jarvis posts it in the first comment).
- Music: `local_mp3_random` with a type and mood.
- Unique job_id with the date.
