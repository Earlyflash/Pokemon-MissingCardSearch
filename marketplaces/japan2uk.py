"""
Japan2UK (japan2uk.com), a UK Shopify shop with prices in GBP. This plugin
reads its Japanese singles and Japanese graded cards collections.

Each set is one search of the shop's in-stock listings for its set code,
through Shopify's catalog search (see shopify_ucp.py): about 300 results,
2 requests, for MEGA Dream ex. Reading the whole singles collection's
products.json instead (about 21,000 products, 86 requests, most of them out
of stock) brought on so many 429s that it took 5 hours a night.

Every card title ends with the set code, the card number and the kind:

    Pokemon Gengar ex SAR 30th Celebration m6a 131/103 Japanese Single Card
    Pokemon Boss's Orders Non Holo Event Organizer Promo 084/M-P Japanese Single Card
    Pokemon Altaria Holo Dragon Storm sm6a 031/053 Japanese Graded Card PSA 10 #153131669

so a card matches on number plus set: the code equal to its TCGdex set id,
or a promo number's code ("M-P") equal to its set id. A few XY-era codes
differ from TCGdex's (XY1 covers both Collection X and Y, "xy11 Bb" is
XY11a) and are mapped in CODE_ALIASES/NAME_ALIASES. Titles without a
number over a total (sealed products, "059 Base Set") never match.

Each product has one variant, one listing with its own stock flag; only
listings in stock become offers, and graded cards ("Japanese Graded Card")
come back from the same search.
"""
import re
from decimal import Decimal

from marketplaces import shopify_ucp
from marketplaces.base import MATCH_EXACT, Marketplace, Offer
from marketplaces.cardcargo import normalize_code
from marketplaces.deckdhq import normalize_number, normalize_text

SHOP = "https://www.japan2uk.com"
PRODUCT_PAGE = SHOP + "/products/{handle}?variant={variant}"

TITLE = re.compile(r"\s(?:(?P<prefix>xy\d+)\s+)?(?P<code>\S+)\s+(?P<number>[^\s/]+)/(?P<total>[^\s/]+)"
                   r"\s+Japanese (?:Single|Graded) Card\b(?! Set)", re.I)
# Title code -> TCGdex set id, where the two differ.
CODE_ALIASES = {"xy8bb": "xy8a", "xy8br": "xy8b", "xy11bb": "xy11a", "xy11br": "xy11b"}
# Title code shared by two TCGdex sets -> {words in the title: set id}.
NAME_ALIASES = {"xy1": {"collection x": "xy1a", "collection y": "xy1b"},
                "xy5": {"gaia volcano": "xy5a", "tidal storm": "xy5b"}}
# TCGdex set id -> what to search for, where titles spell its code differently
# ("xy11 Bb" for XY11a): the shared code finds both halves, and matching
# tells them apart.
SEARCH_CODES = {"xy8a": "xy8", "xy8b": "xy8", "xy11a": "xy11", "xy11b": "xy11",
                "xy1a": "xy1", "xy1b": "xy1", "xy5a": "xy5", "xy5b": "xy5"}
CONDITIONS = {"mint": "NM", "near mint": "NM", "light play": "LP", "lightly played": "LP",
              "moderate play": "MP", "moderately played": "MP",
              "heavy play": "HP", "heavily played": "HP", "damaged": "DMG"}
GRADE = re.compile(r"\b(PSA|BGS|CGC|SGC|ARS|ACE|TAG|Beckett)\s*(\d+(?:\.\d)?)\b", re.I)


def parse_title(title):
    """{number, set_id} from a product title, or None if it has no set code
    and card number. `set_id` is normalised (see normalize_code): the title's
    set code mapped to TCGdex's id, or a promo number's code ("M-P" in
    "084/M-P")."""
    m = TITLE.search(title or "")
    if not m:
        return None
    total = m.group("total")
    if not total.isdigit():
        set_id = normalize_code(total)
    else:
        set_id = normalize_code((m.group("prefix") or "") + m.group("code"))
        set_id = CODE_ALIASES.get(set_id, set_id)
        words = normalize_text(title)
        for name, alias in NAME_ALIASES.get(set_id, {}).items():
            if name in words:
                set_id = alias
    return {"number": normalize_number(m.group("number")), "set_id": set_id}


def matches(parsed, card):
    """True if a parsed title is this card: same card number and set id."""
    return bool(parsed) and parsed["number"] == normalize_number(card.local_id) \
        and parsed["set_id"] == normalize_code(card.set_id)


def condition(variant):
    """NM/LP/MP/HP/DMG from the variant's Condition option ("Mint" is the
    shop's ungraded condition), else None."""
    label = shopify_ucp.option(variant, "Condition") or variant.get("title") or ""
    return CONDITIONS.get(label.strip().lower())


def search_query(set_id):
    """What to search the shop for to find a set's cards: its code as the
    titles spell it ("m2a", "sv-p", "xy11")."""
    code = normalize_code(set_id)
    return SEARCH_CODES.get(code, set_id.lower())


def grade(product):
    """'PSA 10', 'ARS 10', ... when the title names a grading company and
    grade after "Japanese Graded Card", else None."""
    _, graded, rest = product.get("title", "").partition("Japanese Graded Card")
    m = GRADE.search(rest) if graded else None
    if not m:
        return None
    company = m.group(1).upper() if m.group(1).lower() != "beckett" else "BGS"
    return f"{company} {m.group(2)}"


class Japan2UK(Marketplace):
    id = "japan2uk"
    name = "Japan2UK"
    languages = {"ja"}     # only titles ending "Japanese Single/Graded Card" match
    min_interval = 1.0
    rate_group = "shopify"  # Shopify throttles one connection across all its shops

    def search_set(self, cards, ctx):
        query = search_query(cards[0].set_id)
        # Results are ranked by relevance: stop paging once a page has no
        # card from the set(s) this code covers.
        sets = {normalize_code(c.set_id) for c in cards} | {s for s, q in SEARCH_CODES.items() if q == query}

        def from_set(page):
            return any((parse_title(p.get("title")) or {}).get("set_id") in sets for p in page)

        products = shopify_ucp.search_catalog(ctx, SHOP, query, keep_going=from_set)
        ctx.debug(f"{len(products)} in-stock product(s) found for {query!r}")
        offers = []
        for product in products:
            parsed = parse_title(product.get("title"))
            hits = [c for c in cards if matches(parsed, c)]
            if not hits:
                continue
            for variant in product.get("variants", []):
                price = shopify_ucp.price(variant)
                if not shopify_ucp.in_stock(variant) or price is None:
                    continue
                for card in hits:
                    offers.append(Offer(
                        marketplace=self.id,
                        card_id=card.card_id,
                        url=PRODUCT_PAGE.format(handle=product["handle"],
                                                variant=shopify_ucp.numeric_id(variant.get("id"))),
                        price=price,
                        currency="GBP",
                        title=product.get("title", ""),
                        match=MATCH_EXACT,
                        condition=condition(variant),
                        grade=grade(product),
                    ))
        return offers


PLUGIN = Japan2UK()
