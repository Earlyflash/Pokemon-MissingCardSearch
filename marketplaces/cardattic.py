"""
The Card Attic (thecardatticshop.co.uk), a small UK Shopify shop with
prices in GBP. This plugin reads its Japanese singles.

The shop has a few hundred products in stock, so the plugin reads all of
them once per run (2 requests) through Shopify's catalog search (see
shopify_ucp.py) and matches missing cards locally. It used to read the
Japanese singles collection's products.json, which Shopify answered with
429s most nights. The search can't be limited to that collection, so it
finds the shop's English cards too. Their set names mostly differ, but a
few sets have one name in both languages (SHARED_SETS): a card from one of
those is only `uncertain` unless its title gives the Japanese set code or
says it's Japanese.

Titles are hand-written as " - "-separated parts: the card name, the card
number over the printed total, and the shop's English set name, sometimes
led by the set code, in either order:

    Steelix - 033/054 - XY11-Bb: Fever-Burst Fighter
    Blastoise ex - 202/165 - SV2a: Pokemon Card 151
    Hop's Zacian ex - Battle Partners - 069/100

The English set names are the same ones Total Cards uses, so they map to
TCGdex set ids through totalcards.SET_IDS; a set code equal to the card's
TCGdex set id (after Japan2UK's XY aliases, "XY11-Bb" is XY11a) or a set
name equal to the card's own also matches. A card matches on number plus
set.

Each product is one card with one "Default Title" variant. The condition
is only stated in the description ("The condition of this card is Near
Mint.", "... is Moderately Played - with a scratch ..."), so it's read from
there and mapped to base.CONDITIONS; a product with no description has an
unknown condition.
"""
import html
import re
from decimal import Decimal

from marketplaces import shopify_ucp
from marketplaces.base import MATCH_EXACT, MATCH_UNCERTAIN, Marketplace, Offer
from marketplaces.cardcargo import normalize_code
from marketplaces.deckdhq import normalize_number, normalize_text
from marketplaces.japan2uk import CODE_ALIASES
from marketplaces.totalcards import SET_IDS

SHOP = "https://thecardatticshop.co.uk"
PRODUCT_PAGE = SHOP + "/products/{handle}"

NUMBER = re.compile(r"^(?P<number>\d+)/(?P<total>\d+)$")
CODE_PREFIX = re.compile(r"^(?P<code>[A-Za-z]{1,3}\d+[A-Za-z]?(?:-[A-Za-z]{1,2})?)\s*:\s*(?P<name>.+)$")
CONDITION = re.compile(r"condition of this card is\s*:?\s*(?P<condition>[A-Za-z][A-Za-z ]*?)\s*(?:[.,\-(]|$)", re.I)
CONDITIONS = {"mint": "NM", "near mint": "NM", "lightly played": "LP", "light played": "LP",
              "excellent": "LP", "moderately played": "MP", "played": "MP",
              "heavily played": "HP", "damaged": "DMG", "poor": "DMG"}
TAGS = re.compile(r"<[^>]+>")
# Japanese sets whose English set has the same name (normalised ids): 151,
# Black Bolt, White Flare, Pokemon GO and 30th Celebration.
SHARED_SETS = {"sv2a", "sv11b", "sv11w", "s10b", "m6a"}
# Printed totals only the English set has, so such a card isn't Japanese.
ENGLISH_TOTALS = {"s10b": "78"}
JAPANESE = re.compile(r"\b(?:Japanese|JPN?)\b", re.I)
GRADE = re.compile(r"(?:^|\s)(PSA|BGS|CGC|SGC|ACE|TAG)\s*(\d+(?:\.\d)?)\s*$", re.I)


def parse_title(title):
    """{number, total, codes, sets} from a product title, or None if no " - " part
    is a card number over a total. `codes` are normalised set-code prefixes
    ("xy11bb"), `sets` normalised set names, both from the parts after the
    card name."""
    parts = [p.strip() for p in (title or "").split(" - ")]
    number, total, codes, sets = None, None, [], []
    for part in parts[1:]:
        m = NUMBER.match(part)
        if m and number is None:
            number, total = normalize_number(m.group("number")), normalize_number(m.group("total"))
            continue
        m = CODE_PREFIX.match(part)
        if m:
            codes.append(normalize_code(m.group("code")))
            part = m.group("name")
        sets.append(normalize_text(part))
    if number is None:
        return None
    return {"number": number, "total": total, "codes": codes, "sets": sets}


def parse_condition(body_html):
    """One of base.CONDITIONS from a product description, or None."""
    text = " ".join(html.unescape(TAGS.sub(" ", body_html or "")).split())
    m = CONDITION.search(text)
    return CONDITIONS.get(m.group("condition").lower()) if m else None


def grade(title):
    """'PSA 10' when the title ends in a grade, else None."""
    m = GRADE.search(title or "")
    return f"{m.group(1).upper()} {m.group(2)}" if m else None


def match_level(parsed, title, card):
    """MATCH_EXACT or MATCH_UNCERTAIN if this listing is the card, else None."""
    if not matches(parsed, card):
        return None
    set_id = normalize_code(card.set_id)
    if set_id not in SHARED_SETS or JAPANESE.search(title) \
            or any(CODE_ALIASES.get(code, code) == set_id for code in parsed["codes"]):
        return MATCH_EXACT
    return None if parsed["total"] == ENGLISH_TOTALS.get(set_id) else MATCH_UNCERTAIN


def matches(parsed, card):
    """True if a parsed title is this card: same number, and the set by
    code, by the shop's English set name, or by the card's own set name."""
    if not parsed or parsed["number"] != normalize_number(card.local_id):
        return False
    set_id, set_name = normalize_code(card.set_id), normalize_text(card.set_name)
    if any(CODE_ALIASES.get(code, code) == set_id for code in parsed["codes"]):
        return True
    return any(normalize_code(SET_IDS.get(s)) == set_id or (set_name and s == set_name)
               for s in parsed["sets"])


class CardAttic(Marketplace):
    id = "cardattic"
    name = "The Card Attic"
    languages = {"ja"}     # English cards are skipped (see SHARED_SETS)
    min_interval = 1.0
    rate_group = "shopify"  # Shopify throttles one connection across all its shops

    def catalogue(self, ctx):
        """[(product, parsed title)] for every in-stock product in the shop,
        read once per run."""
        if "products" not in ctx.state:
            products = shopify_ucp.whole_shop(ctx, SHOP)
            ctx.debug(f"{len(products)} in-stock products in the shop")
            ctx.state["products"] = [(p, parse_title(p.get("title"))) for p in products]
        return ctx.state["products"]

    def search_set(self, cards, ctx):
        by_number = {}
        for card in cards:
            by_number.setdefault(normalize_number(card.local_id), []).append(card)
        offers = []
        for product, parsed in self.catalogue(ctx):
            candidates = by_number.get(parsed["number"], []) if parsed else []
            levels = [(c, match_level(parsed, product.get("title", ""), c)) for c in candidates]
            hits = [(c, level) for c, level in levels if level]
            if not hits:
                continue
            graded = grade(product.get("title"))
            condition = None if graded else parse_condition(product.get("body_html"))
            for variant in product.get("variants", []):
                if not variant.get("available") or variant.get("price") is None:
                    continue
                title = product.get("title", "")
                if variant.get("title") not in (None, "", "Default Title"):
                    title += f" ({variant['title']})"
                for card, level in hits:
                    offers.append(Offer(
                        marketplace=self.id,
                        card_id=card.card_id,
                        url=PRODUCT_PAGE.format(handle=product["handle"]),
                        price=Decimal(str(variant["price"])),
                        currency="GBP",
                        title=title,
                        match=level,
                        condition=condition,
                        grade=graded,
                    ))
        return offers


PLUGIN = CardAttic()
