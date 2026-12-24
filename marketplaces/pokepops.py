"""
Pokepops (pokepops.cards), a small UK Shopify shop with prices in GBP that
sells Japanese singles, from vintage to the latest sets.

The shop has a few hundred products in stock, so the plugin reads all of them
once per run (one request) through Shopify's catalog search (see
shopify_ucp.py) and matches missing cards locally.

Titles are written several ways, but the tags hold the same facts for each
card: the number over the set total, the set code and the set name:

    Mega Starmie ex M3 111/080
        tagged 111/080, M3, Nihil Zero, Pokemon - Japanese
    Mega Dragonite ex 246/193 Mega Dream ex SAR NM
        tagged 246/193, M2A, Mega Dream ex, Pokemon - Japanese
    Silvally Art Rare M5 093/081 - Abyss Eye
        tagged 093/081, M5: Abyss Eye, Pokemon - Japanese

so a card matches on number plus set: a tag equal to its TCGdex set id, a
promo number's code ("SV-P" in "216/SV-P") equal to its set id, or, when no
tag is its set code, a tag that's the set's English name. Only products tagged
"Pokemon - Japanese" are read. Vintage cards with only a Pokedex number never
match, and nor do the shop's blocks of random cards.

A product has a variant for each condition in stock.
"""
import re
from decimal import Decimal

from marketplaces import shopify_ucp
from marketplaces.base import MATCH_EXACT, Marketplace, Offer
from marketplaces.cardcargo import normalize_code
from marketplaces.deckdhq import normalize_number, normalize_text
from marketplaces.totalcards import SET_IDS

SHOP = "https://pokepops.cards"
PRODUCT_PAGE = SHOP + "/products/{handle}?variant={variant}"

JAPANESE_TAG = "pokemon - japanese"
NUMBER = re.compile(r"(?<![\w/])(?P<number>\d+)/(?P<total>\d+|[A-Za-z]{1,3}-P)(?![\w/])")
SET_CODE = re.compile(r"^(?:SV|SM|XY|BW|DP|CP|S|M|L)\d+[A-Za-z]?$", re.I)
CONDITIONS = {"mint": "NM", "near mint": "NM", "light play": "LP", "light played": "LP", "lightly played": "LP",
              "moderately played": "MP", "heavy played": "HP", "heavily played": "HP", "damaged": "DMG"}


def parse_product(product):
    """{number, set_ids} for a Japanese single, else None. `set_ids` are
    normalised (see normalize_code): the promo number's code, else the
    set-code tags, else what the set-name tags map to."""
    tags = [t.strip() for t in product.get("tags") or []]
    if JAPANESE_TAG not in (t.lower() for t in tags):
        return None
    m = NUMBER.search(product.get("title") or "")
    if not m:
        return None
    if not m.group("total").isdigit():
        set_ids = {normalize_code(m.group("total"))}
    else:
        # "M5: Abyss Eye" is a code and a name in one tag.
        parts = [part.strip() for t in tags for part in t.split(": ", 1)]
        set_ids = {normalize_code(p) for p in parts if SET_CODE.match(p)} \
            or {normalize_code(SET_IDS[normalize_text(p)]) for p in parts if normalize_text(p) in SET_IDS}
    return {"number": normalize_number(m.group("number")), "set_ids": set_ids}


def matches(parsed, card):
    """True if a parsed product is this card: same card number and set id."""
    return bool(parsed) and parsed["number"] == normalize_number(card.local_id) \
        and normalize_code(card.set_id) in parsed["set_ids"]


class Pokepops(Marketplace):
    id = "pokepops"
    name = "Pokepops"
    languages = {"ja"}     # only products tagged Japanese match
    min_interval = 1.0
    rate_group = "shopify"  # Shopify throttles one connection across all its shops

    def catalogue(self, ctx):
        """[(product, parsed)] for every in-stock product in the shop, read
        once per run."""
        if "products" not in ctx.state:
            products = shopify_ucp.whole_shop(ctx, SHOP)
            ctx.debug(f"{len(products)} in-stock products in the shop")
            ctx.state["products"] = [(p, parse_product(p)) for p in products]
        return ctx.state["products"]

    def search_set(self, cards, ctx):
        offers = []
        for product, parsed in self.catalogue(ctx):
            hits = [c for c in cards if matches(parsed, c)]
            if not hits:
                continue
            for variant in product.get("variants", []):
                if not variant.get("available") or variant.get("price") is None:
                    continue
                for card in hits:
                    offers.append(Offer(
                        marketplace=self.id,
                        card_id=card.card_id,
                        url=PRODUCT_PAGE.format(handle=product["handle"], variant=variant["id"]),
                        price=Decimal(str(variant["price"])),
                        currency="GBP",
                        title=product.get("title", ""),
                        match=MATCH_EXACT,
                        condition=CONDITIONS.get((variant.get("title") or "").strip().lower()),
                    ))
        return offers


PLUGIN = Pokepops()
