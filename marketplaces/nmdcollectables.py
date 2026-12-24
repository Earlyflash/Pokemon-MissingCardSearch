"""
NMD Collectables (nmdcollectables.co.uk), a UK Shopify shop with prices in
GBP. The whole shop is Japanese cards.

Each set is two searches of the shop's in-stock listings, for its code and
its name, through Shopify's catalog search (see shopify_ucp.py). The plugin
used to read the whole shop's products.json (11 pages), which Shopify's 429s
held up for 6-16 minutes a night. The shop has more in stock than one search
returns, so it's searched set by set.

Titles carry the card name, number over the set total, rarity and set name,
usually with the set code, in no fixed order:

    Suicune - 026/080 - Rare - m2 - Inferno X
    Snorunt - 200/193 - AR - Mega Dream EX - m2a
    Litwick - 015/086 - Pokeball Reverse - Black Bolt
    Greedent - 314/190 - Baby Shiny - Shiny Treasure EX

so a card's set is the title part that's a known TCGdex set id, else the one
that's a set name Total Cards' SET_IDS (plus this shop's own spellings)
knows, and a card matches on that set id plus number.
Products with no number over a total (booster boxes, bundles, decks) never
match. Poké Ball and Master Ball reverse holos are their own products with
the same number as the plain print; they match too, and the offer's title
names the print.

Each product has one variant, one listing with its own stock flag; only
listings in stock become offers. The shop doesn't state a condition per
card, so condition is left unknown.
"""
import re
from decimal import Decimal

from marketplaces import shopify_ucp
from marketplaces.base import MATCH_EXACT, Marketplace, Offer
from marketplaces.cardcargo import normalize_code
from marketplaces.deckdhq import normalize_number, normalize_text
from marketplaces.totalcards import SET_IDS as TOTALCARDS_SET_IDS

SHOP = "https://www.nmdcollectables.co.uk"
PRODUCT_PAGE = SHOP + "/products/{handle}?variant={variant}"

# The shop's English set name -> TCGdex set id, where Total
# Cards' names differ.
SET_IDS = dict(TOTALCARDS_SET_IDS)
SET_IDS.update({normalize_text(name): set_id for name, set_id in {
    "30th Celebration": "M6a", "Mega Dream": "M2a", "Mega Dream ex": "M2a", "Shiny Treasure": "SV4a", "Shiny Treasure ex": "SV4a",
    "Terastal Festival": "SV8a", "Terastal Fest ex": "SV8a", "Triple Beat": "SV1a",
}.items()})
KNOWN_IDS = {normalize_code(set_id) for set_id in SET_IDS.values()}

NUMBER = re.compile(r"(?<![\w/])(?P<number>\d+)/(?P<total>\d+)(?![\w/])")


def title_set(title):
    """The normalised TCGdex set id a title names (see normalize_code): by
    its code if it has one, else by its set name; None if neither is known."""
    parts = [p.strip() for p in title.split(" - ")[1:]]
    for part in parts:
        if normalize_code(part) in KNOWN_IDS:
            return normalize_code(part)
    for part in parts:
        if normalize_text(part) in SET_IDS:
            return normalize_code(SET_IDS[normalize_text(part)])
    return None


def parse_product(product):
    """{number, set_id} for a product, or None if its title has no card
    number over a total or names no known set."""
    title = product.get("title") or ""
    m = NUMBER.search(title)
    set_id = title_set(title)
    if not m or not set_id:
        return None
    return {"number": normalize_number(m.group("number")), "set_id": set_id}


def matches(parsed, card):
    """True if a parsed product is this card: same card number and set id."""
    return bool(parsed) and parsed["number"] == normalize_number(card.local_id) \
        and parsed["set_id"] == normalize_code(card.set_id)


class NMDCollectables(Marketplace):
    id = "nmdcollectables"
    name = "NMD Collectables"
    languages = {"ja"}     # the shop sells Japanese cards only
    min_interval = 1.0
    rate_group = "shopify"  # Shopify throttles one connection across all its shops

    def catalogue(self, ctx, cards):
        """(product, parsed) for every in-stock product the shop's catalog
        search finds for this set's code and name."""
        products = shopify_ucp.search_products(ctx, SHOP, shopify_ucp.set_queries(cards))
        ctx.debug(f"{len(products)} in-stock product(s) found for {cards[0].set_id}")
        return [(p, parse_product(p)) for p in products]

    def search_set(self, cards, ctx):
        offers = []
        for product, parsed in self.catalogue(ctx, cards):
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
                    ))
        return offers


PLUGIN = NMDCollectables()
