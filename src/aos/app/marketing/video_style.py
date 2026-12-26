"""Which video style suits a product, and the few words its motion edit shows.

Garments get a lookbook (a model in them, full look to close-ups); everything else - Bazaar's
home and lifestyle products - gets a flat-lay (the item on a surface, panned and pushed in on).
"""

from __future__ import annotations

import re

from aos.ports.media import Product, VideoBrief

LOOKBOOK, FLATLAY = "lookbook", "flatlay"
STYLES = (LOOKBOOK, FLATLAY)
GARMENT = re.compile(
    r"\b(kurta|kurti|kurtis|kurtas|saree|sari|lehenga|dupatta|anarkali|gown|dress|co-?ord|"
    r"tunic|top|tops|tee|t-shirt|tshirt|shirt|hoodie|sweatshirt|jacket|blouse|skirt|palazzo|"
    r"salwar|suit|set|pant|pants|trouser|trousers|jeans|shorts|leggings|nightwear|kaftan|"
    r"ethnic|apparel|clothing|wear|polo)\b",
    re.IGNORECASE,
)
NOT_WORN = re.compile(
    r"\b(bedsheet|bed sheet|pillow|cushion|curtain|towel|quilt|blanket|mat|rug|bottle|jar|"
    r"container|shaker|kitchen|clock|stand|holder|keychain|diary|bag|umbrella|iron|lamp|"
    r"decor|jewell?ery|earrings?|bracelet|necklace|haram|cap|mug)\b",
    re.IGNORECASE,
)
SHORTEST, LONGEST = 2, 42


def default_style(product: Product, brand: str) -> str:
    """Lookbook for something worn, flat-lay for the rest; GHUMR sells garments."""
    words = f"{product.category} {product.title} {product.slug.replace('-', ' ')}"
    if NOT_WORN.search(words):
        return FLATLAY
    if GARMENT.search(words) or brand == "ghumr":
        return LOOKBOOK
    return FLATLAY


def chosen_style(asked: str, product: Product, brand: str) -> str:
    wanted = asked.strip().lower().replace("-", "")
    return wanted if wanted in STYLES else default_style(product, brand)


def captions(product: Product, brief: VideoBrief, voice: str) -> tuple[str, ...]:
    """The name, one feature, and the price unless the brand's voice keeps prices off creative."""
    name = _short(brief.title or product.title)
    feature = next(
        (
            _short(s.caption)
            for s in brief.scenes
            if s.caption.strip() and _short(s.caption).lower() != name.lower()
        ),
        "",
    )
    price = "" if "never prices" in voice.lower() else product.price.strip()
    return tuple(line for line in (name, feature, price) if len(line) >= SHORTEST)


def _short(text: str) -> str:
    clean = " ".join(text.split())
    if len(clean) <= LONGEST:
        return clean
    cut = clean[:LONGEST].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-")
