"""
The Poké Store (thepokestore.co.uk), a UK Shopify shop in Stevenage with
prices in GBP. This plugin reads its Japanese singles collection.

Each set is one search of the shop's in-stock listings for the set's name,
through Shopify's catalog search (see shopify_ucp.py), which matches the
product's tag: about 70-160 results, one request, per set. Reading the whole
Japanese singles collection's products.json instead (about 10 requests)
drew Shopify's 429s, and took nearly an hour a night once they piled up.
On 2026-11-29 every tagged result for the nine sets being collected was in
the Japanese singles collection, bar two new /080 listings.

Every product title is just the card number and name, and the set is the
product's one tag:

    001/062 Froslass ex          tagged "Raging Surf"
    010/086 Virizion             tagged "White Flare"

The shop also has one collection per set, titled with the set code
("Raging Surf (sv3a)"), so the plugin reads the collection list (kept for a
week) to turn a tag into a code, and to search by the shop's name for a set. A card matches on number plus set: the tag's code
equal to its TCGdex set id, or the tag equal to its set name.

A product's variants are its prints ("Non-Holo", "Holo", "Poké Ball Holo"),
each with its own price and stock flag; only variants in stock become
offers, with the print named in the offer's title. The shop doesn't state a
condition per card, so condition is left unknown.
"""
import re
from decimal import Decimal

from marketplaces import shopify_ucp
from marketplaces.base import MATCH_EXACT, Marketplace, Offer
from marketplaces.cardcargo import normalize_code
from marketplaces.deckdhq import normalize_number, normalize_text

SHOP = "https://thepokestore.co.uk"
COLLECTIONS_URL = SHOP + "/collections.json?limit={limit}&page={page}"
PRODUCT_PAGE = SHOP + "/products/{handle}?variant={variant}"
PAGE_SIZE = 250  # Shopify's maximum
MAX_PAGES = 100  # safety stop
COLLECTIONS_MAX_AGE = 7 * 86400  # the set list hardly changes

TITLE = re.compile(r"^\s*(?P<number>\d+)/(?P<total>\d+)\s+(?P<name>.+?)\s*$")
SET_COLLECTION = re.compile(r"^(?P<name>.+?)\s*\((?P<code>[A-Za-z]{1,3}\d+[A-Za-z]?)\)\s*$")


def parse_title(title):
    """{number, name} from a product title, or None if it doesn't start
    with a number over a total."""
    m = TITLE.match(title or "")
    if not m:
        return None
    return {"number": normalize_number(m.group("number")), "name": m.group("name")}


def set_codes(collections):
    """{normalised set name: normalised set code} from collection titles
    like "Raging Surf (sv3a)"."""
    codes = {}
    for collection in collections:
        m = SET_COLLECTION.match(collection.get("title") or "")
        if m:
            codes[normalize_text(m.group("name"))] = normalize_code(m.group("code"))
    return codes


def matches(parsed, tags, codes, card):
    """True if a product is this card: same card number, and one of its
    tags is the card's set by code or by name."""
    if not parsed or parsed["number"] != normalize_number(card.local_id):
        return False
    set_id, set_name = normalize_code(card.set_id), normalize_text(card.set_name)
    for tag in tags:
        tag = normalize_text(tag)
        if codes.get(tag) == set_id or (set_name and tag == set_name):
            return True
    return False


class ThePokeStore(Marketplace):
    id = "thepokestore"
    name = "The Poké Store"
    languages = {"ja"}     # Japanese singles; English sets carry other names
    min_interval = 1.0
    rate_group = "shopify"  # Shopify throttles one connection across all its shops

    def set_codes(self, ctx):
        """({normalised set name: normalised set code}, {code: the shop's
        names for it, as written}), from the shop's collection list, read
        once per run (and kept a week)."""
        if "codes" not in ctx.state:
            collections = []
            for page in range(1, MAX_PAGES + 1):
                rows = ctx.fetch(COLLECTIONS_URL.format(limit=PAGE_SIZE, page=page), as_json=True,
                                 max_age=COLLECTIONS_MAX_AGE).get("collections", [])
                collections.extend(rows)
                if len(rows) < PAGE_SIZE:
                    break
            ctx.state["codes"] = set_codes(collections)
            names = {}
            for collection in collections:
                m = SET_COLLECTION.match(collection.get("title") or "")
                if m:
                    names.setdefault(normalize_code(m.group("code")), []).append(m.group("name"))
            ctx.state["names"] = names
            ctx.debug(f"{len(ctx.state['codes'])} set codes")
        return ctx.state["codes"], ctx.state["names"]

    def search_set(self, cards, ctx):
        codes, shop_names = self.set_codes(ctx)
        # Search by the shop's own name(s) for the set, found by its code, else ours.
        names = shop_names.get(normalize_code(cards[0].set_id)) or [cards[0].set_name]
        by_number = {}
        for card in cards:
            by_number.setdefault(normalize_number(card.local_id), []).append(card)
        offers, seen = [], set()
        for name in names:
            def tagged(page, name=normalize_text(name)):
                return any(normalize_text(t) == name for p in page for t in p.get("tags") or [])

            for product in shopify_ucp.search_catalog(ctx, SHOP, name, keep_going=tagged):
                if product.get("id") in seen:
                    continue
                seen.add(product.get("id"))
                parsed = parse_title(product.get("title"))
                candidates = by_number.get(parsed["number"], []) if parsed else []
                tags = product.get("tags") or []
                hits = [c for c in candidates if matches(parsed, tags, codes, c)]
                if not hits:
                    continue
                for variant in product.get("variants", []):
                    price = shopify_ucp.price(variant)
                    if not shopify_ucp.in_stock(variant) or price is None:
                        continue
                    title = f"{product.get('title', '')} ({variant.get('title')}) [{', '.join(tags)}]"
                    for card in hits:
                        offers.append(Offer(
                            marketplace=self.id,
                            card_id=card.card_id,
                            url=PRODUCT_PAGE.format(handle=product["handle"],
                                                    variant=shopify_ucp.numeric_id(variant.get("id"))),
                            price=price,
                            currency="GBP",
                            title=title,
                            match=MATCH_EXACT,
                        ))
        return offers


PLUGIN = ThePokeStore()
