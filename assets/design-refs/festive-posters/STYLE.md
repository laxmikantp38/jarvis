# GHUMR festive poster style (the look every reel and post copies)

Reference images: `assets/design-refs/festive-posters/poster-2.png` to `poster-11.png` (the owner's
10 posters; poster-1 does not exist). Read them with the image viewer before designing anything.
The loader `src/aos/app/marketing/style_guide.py` injects the BRIEF block below into the briefs of
the video editor (Zoya), the content manager (Meera), the growth lead (Kabir) and into QA.

<!-- brief:start -->
GHUMR POSTER STYLE (refs: assets/design-refs/festive-posters/STYLE.md, poster-2..11.png).
Every reel beat: the real GHUMR logo (never redrawn) centred in a cream header; under it a large
italic serif HEADLINE, a thin divider with a small star and a small serif TAGLINE; the photo of
the model in the product starts below the header, so no text is ever over the face or the
garment. The reel tool places all of this itself. Maroon on cream.
CATCHY = headline 1-3 words, tagline max 6 words; occasion-, colour- or mood-led ("Party Pink",
"Christmas Red", "Sparkle Gold", "New Year Looks"); vivid, active, a feeling not a spec; a
different headline and pattern on every reel of the day and week. No filler ("Beautiful dress",
"New collection", "Best quality"). Never: prices, discounts, false urgency, "AI"/"UGC", claims
about material or quality the product data does not state. Mid-December: Christmas and New Year,
no Diwali. Pass `headlines` to marketing.make_video as one "headline | tagline" line per scene.
<!-- brief:end -->

## Layout

- Reels (the owner's rule, 2026-12-31): logo and words live in a cream header, the photo fills the
  frame below it. Nothing is laid on the photo. The points below are for still posters.
- Canvas 9:16 portrait. The photo is full bleed: model, garment and a soft festive atmosphere
  (warm bokeh lights, pine branches, red baubles, gold gift boxes, lanterns, fireworks, a palace
  at golden hour). Props sit at the edges and never cover the garment.
- Logo (lotus/dancer mark, GHUMR wordmark, WEAR YOUR JOURNEY): centred at the top, about 30% of the
  width, always the brand's own file. On a busy or dark photo it gets a soft cream haze.
- Text block: top-centre under the logo (posters 2, 7, 8, 10, 11), or beside the model where the
  background is empty (posters 4, 5, 6, 9). It never covers the face or the garment. If no free
  area exists the beat carries the logo only.
- Reels and Shorts: keep text out of the bottom 20% and the right-edge button column.

## Typography and colour

- Headline: large elegant italic serif (Georgia italic stands in), two lines, 1-3 words
  ("Party / Pink", "Evergreen / Grace", "New Year / Looks"). Sometimes one word takes the accent.
- Divider: a thin line each side of a small star, centred between headline and tagline.
- Tagline: smaller, lighter upright serif, 1-2 lines, max 6 words.
- Light backgrounds (cream, blush, gold haze): deep maroon (#7A1020 to #851E20) text.
- Dark backgrounds (deep red, plum night sky): gold (#E8C170) headline, cream tagline.
- A soft scrim is added only when the photo behind the text would otherwise be hard to read.

## Catchy copy

Short and punchy: headline 1-3 words, tagline max 6 words. A hook that stops the scroll,
emotional or occasion-led, colour- or mood-led like the posters. Active, vivid words; a benefit or
a feeling over spec wording. Different on every reel of the day, and not the same headline
pattern or words twice in a week. No generic filler.

Good headlines (15+): Party Pink; Christmas Red; Sparkle Gold; Evergreen Grace; New Year Looks;
Celebration Styles; Festive Favourites; Midnight Plum; Twirl Season; Merry & Bright; Golden Hour;
Rani Pink Glow; Ivory Dreams; Candlelight Edit; Ring In Style; Fresh Start Glam; Jingle Glow;
Wine & Shine; Peach Parade; Gathering Glow.

Good taglines: Playful, Festive & Chic; For Bright Celebrations; A Festive Favourite; Elegant Hues
for Every Gathering; Begin the Year in Ethnic Elegance; For Every Special Moment; Made for Merry
Nights; Sparkle Into Midnight; Dress the Season; Glow Into the Party.

Bad (never): "Beautiful dress", "New collection", "Best quality", "Latest trending kurta",
"Buy now", "Flat 40% off", "Only 3 left", "Pure silk, premium quality" (a claim the data does not
state), "AI made look", "UGC style", "Diwali special" (wrong season).

Safety: no prices, discounts, false urgency; no "AI" or "UGC" in frame; no quality or material
claim that is not in the product data.

## Season

Date-aware. 1 to 25 December: Christmas (red, gold, evergreen, gifts, lights). 26 December to
5 January: New Year (night sky, fireworks, plum, gold). Otherwise: festive and everyday elegance.
Never Diwali in this window.

## The 10 posters

| File | Headline | Tagline | Product colour / mood |
|---|---|---|---|
| poster-2 | Christmas & New Year Edit | Festive Ethnic Wear for Celebrations & New Beginnings | red anarkali, cream room, tree and gift boxes |
| poster-3 | Christmas Red | A Festive Favourite | red saree, deep red wall, gold gifts; gold/cream text |
| poster-4 | Sparkle Gold | For Bright Celebrations | mustard-gold saree, left of frame; maroon text right |
| poster-5 | Evergreen Grace | Elegant Hues for Every Gathering | green anarkali and dupatta, cream background |
| poster-6 | Party Pink | Playful, Festive & Chic | rani-pink anarkali, text right of the model |
| poster-7 | Festive Favourites | Sarees / Anarkalis / Kurtis, Ethnic Sets & More | folded red fabric, lantern; cream text on a maroon brush stroke |
| poster-8 | Style the Festive Season | four occasion icons (parties, New Year, family, outings) | no model; baubles and gifts, maroon text |
| poster-9 | New Year Looks | Begin the Year in Ethnic Elegance | plum anarkali, night sky and fireworks; gold script |
| poster-10 | Celebration Styles | For Every Special Moment | ivory floral anarkali, warm arch; maroon text |
| poster-11 | India's Heritage, Worn Everywhere. | (divider only) | red zari fabric over a palace at sunset |

## Never

Redraw or recolour the logo; put text on the face or the garment; show prices, discounts or
countdowns; write "AI" or "UGC"; use Devanagari (it renders as boxes); use generic filler; repeat a
headline; ignore the season.

## QA checklist (what the checker looks for)

Logo on every beat; a headline (1-3 words) and a tagline (max 6 words) on the text beats; not
generic; not a repeat of a recent headline; no price, discount, urgency, "AI" or "UGC"; text not
over the face (a warning when it sits over the garment).
