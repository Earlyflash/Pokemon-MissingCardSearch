"""
PokePals (pokepals.co.uk), a UK Shopify shop in Norwich with prices in GBP.
It mostly sells English singles, with a few hundred Japanese ones; this
plugin reads the Japanese ones.

The shop has more in stock than one search returns, but searching for the
tag its Japanese singles share finds them all: 252 on 2026-12-25, over 3
requests. So that's searched once per run through Shopify's catalog search
(see shopify_ucp.py). A search for each set brought on 429s with waits of up
to an hour, so if the search fails it isn't tried again for the other sets.

Japanese singles are tagged "Pokemon Japan", with the set's code and name in
a "Set:" tag. The number over the set total is in the title:

    Mega Clefable ex - 112/080 [M3 - 112/080]       tagged Set: M3: Nihil Zero
    Ultra Ball [M2a - 216/193]                      tagged Set: M2a: High Class Pack: MEGA Dream ex
    Squirtle - 170/165 [SV2a]                       tagged Set: SV2a: Pokemon Card 151

so a card matches on number plus the tag's set code equal to its TCGdex set
id. The tag keeps English sets out (30th Celebration's English cards are
tagged "Pokemon", not "Pokemon Japan"). Vintage cards, whose tag has only a
set name and whose title has only a Pokedex number, never match.

Each variant is a condition, language and printing ("Near Mint / Japanese /
Holofoil") with its own stock flag; only Japanese ones in stock become offers.
"""
import re
from decimal import Decimal

from marketplaces import shopify_ucp
from marketplaces.base import MATCH_EXACT, Marketplace, Offer
from marketplaces.cardcargo import normalize_code
from marketplaces.deckdhq import normalize_number

SHOP = "https://pokepals.co.uk"
PRODUCT_PAGE = SHOP + "/products/{handle}?variant={variant}"

JAPANESE_TAG = "Pokemon Japan"
SET_TAG = re.compile(r"^Set:\s*(?P<code>[A-Za-z]{1,3}\d+[A-Za-z+]?)\s*:", re.I)
NUMBER = re.compile(r"(?<![\w/])(?P<number>\d+)/(?P<total>\d+|[A-Za-z]{1,3}-P)(?![\w/])")
CONDITIONS = {"near mint": "NM", "lightly played": "LP", "moderately played": "MP",
              "heavily played": "HP", "damaged": "DMG"}
PLAIN_PRINTINGS = {"", "normal", "holofoil"}


def parse_product(product):
    """{number, set_id} for a Japanese single, else None. `set_id` is
    normalised (see normalize_code): the promo number's code, else the
    code in the "Set:" tag."""
    tags = [t.strip() for t in product.get("tags") or []]
    m = NUMBER.search(product.get("title") or "")
    if not m or JAPANESE_TAG.lower() not in (t.lower() for t in tags):
        return None
    if not m.group("total").isdigit():
        code = m.group("total")
    else:
        code = next((s.group("code") for s in map(SET_TAG.match, tags) if s), None)
    if not code:
        return None
    return {"number": normalize_number(m.group("number")), "set_id": normalize_code(code)}


def matches(parsed, card):
    """True if a parsed product is this card: same card number and set id."""
    return bool(parsed) and parsed["number"] == normalize_number(card.local_id) \
        and parsed["set_id"] == normalize_code(card.set_id)


def options(product, variant):
    """{"condition": "Near Mint", "language": "Japanese", "printing": ...}"""
    names = [(o.get("name") or "").lower() for o in product.get("options") or []]
    return {name: variant.get(f"option{i}") or "" for i, name in enumerate(names, 1)}


class PokePals(Marketplace):
    id = "pokepals"
    name = "PokePals"
    languages = {"ja"}     # only products tagged Japanese match
    min_interval = 1.0
    rate_group = "shopify"  # Shopify throttles one connection across all its shops

    def catalogue(self, ctx):
        """[(product, parsed)] for every in-stock Japanese product, read once
        per run. A failed search fails every set, without asking again."""
        if "error" in ctx.state:
            raise ctx.state["error"]
        if "products" not in ctx.state:
            try:
                products = shopify_ucp.search_products(ctx, SHOP, [JAPANESE_TAG])
            except Exception as e:
                ctx.state["error"] = e
                raise
            found = [(p, parse_product(p)) for p in products]
            ctx.debug(f"{sum(1 for _, parsed in found if parsed)} Japanese single(s) in stock")
            ctx.state["products"] = found
        return ctx.state["products"]

    def search_set(self, cards, ctx):
        offers = []
        for product, parsed in self.catalogue(ctx):
            hits = [c for c in cards if matches(parsed, c)]
            if not hits:
                continue
            for variant in product.get("variants", []):
                chosen = options(product, variant)
                if not variant.get("available") or variant.get("price") is None \
                        or chosen.get("language", "Japanese").lower() != "japanese":
                    continue
                title, printing = product.get("title", ""), chosen.get("printing", "")
                if printing.lower() not in PLAIN_PRINTINGS:
                    title += f" ({printing})"
                for card in hits:
                    offers.append(Offer(
                        marketplace=self.id,
                        card_id=card.card_id,
                        url=PRODUCT_PAGE.format(handle=product["handle"], variant=variant["id"]),
                        price=Decimal(str(variant["price"])),
                        currency="GBP",
                        title=title,
                        match=MATCH_EXACT,
                        condition=CONDITIONS.get(chosen.get("condition", "").lower()),
                    ))
        return offers


PLUGIN = PokePals()
