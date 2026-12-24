"""
Cardmarket (cardmarket.com), the big European marketplace, prices in EUR.

Cardmarket's website blocks automated reads and its API takes no new users,
but it publishes its price guide as a free daily download for anyone to use:
one row per product with, among others, `low` (the cheapest copy currently
listed) and `trend`. That's a price per card, not individual listings, so
this is a price-guide plugin: the core reports it apart from real listings.

`low` covers every copy of the product: for English-set cards that includes
the German, French, Italian... prints and any condition, so the real price
for an English near-mint copy can be higher.

The price guide has no card numbers, so cards are tied to Cardmarket
products through TCGdex, whose card records carry the Cardmarket product id
(`pricing.cardmarket.idProduct`), one request per missing card. Where TCGdex
links a set to the wrong print's products (see MISLINKED_EXPANSIONS), they
are swapped for the right ones using Cardmarket's product list. A new set
TCGdex doesn't have yet is matched by place in Cardmarket's list of the set
(see products_by_place), given every card of it in ctx.state["whole_sets"],
{(set id, language): [MissingCard, ...]}, which price_search.py fills in.
"""
import re
import unicodedata
import urllib.error
import urllib.parse
from decimal import Decimal

from marketplaces.base import (FINISH_BALL, FINISH_ENERGY, FINISH_NORMAL, MATCH_EXACT,
                               Marketplace, Offer)

PRICE_GUIDE_URL = "https://downloads.s3.cardmarket.com/productCatalog/priceGuide/price_guide_6.json"
PRODUCTS_URL = ("https://downloads.s3.cardmarket.com/productCatalog/productList/"
                "products_singles_6.json")
# Sealed products (boosters, boxes, tins...): the only public place that
# names Cardmarket's expansions, via products like "Abyss Eye Booster".
NONSINGLES_URL = ("https://downloads.s3.cardmarket.com/productCatalog/productList/"
                  "products_nonsingles_6.json")
# Expansions with no sealed product to name them, by idExpansion. MEGA Dream
# ex's reverse holos are their own Cardmarket expansion, named as on its page
# (cardmarket.com/en/Pokemon/Products/Singles/MEGA-Dream-ex-Additionals),
# colon included -- without it the deck list box drops the expansion:
# the Energy reverse of each card is V.1 and the Ball (or Team Rocket) one
# V.2, in idProduct order like every other version.
UNBOXED_EXPANSIONS = {6409: "MEGA Dream ex: Additionals"}
# Cardmarket expansions TCGdex links in place of the right one, by TCGdex
# language: {lang: {wrong idExpansion: right idExpansion}}. TCGdex gives the
# Japanese 30th Celebration (M6a) cards the products of Cardmarket's
# Simplified Chinese printing (6603) instead of its Japanese one (6602); the
# two list the same 176 cards in the same idProduct order.
MISLINKED_EXPANSIONS = {"ja": {6603: 6602}}
TCGDEX_CARD_URL = "https://api.tcgdex.net/v2/{lang}/cards/{card_id}"
# A card's Cardmarket product never changes, and TCGdex ignores conditional
# requests, so its card lookups are kept for this long rather than the
# usual cache TTL.
TCGDEX_MAX_AGE = 30 * 24 * 3600
# Cardmarket redirects this to the product's page.
PRODUCT_URL = "https://www.cardmarket.com/en/Pokemon/Products?idProduct={id}"


def product_id(tcgdex_card):
    cm = ((tcgdex_card or {}).get("pricing") or {}).get("cardmarket") or {}
    return cm.get("idProduct")


def product_fixes(products, lang):
    """{wrong idProduct: right idProduct} for TCGdex language `lang`, from
    Cardmarket's product list: each product in a wrong expansion of
    MISLINKED_EXPANSIONS paired with the one in the same place, in idProduct
    order, in the right expansion. Expansions that don't line up card for
    card (the same idMetacard all the way) are left alone, so a change on
    Cardmarket's side can't pair up different cards."""
    def listed(expansion):
        return sorted((p for p in products
                       if p.get("idExpansion") == expansion and p.get("idProduct") is not None),
                      key=lambda p: p["idProduct"])
    fixes = {}
    for wrong, right in MISLINKED_EXPANSIONS.get(lang, {}).items():
        bad, good = listed(wrong), listed(right)
        if bad and len(bad) == len(good) and all(
                b.get("idMetacard") == g.get("idMetacard") for b, g in zip(bad, good)):
            fixes.update((b["idProduct"], g["idProduct"]) for b, g in zip(bad, good))
    return fixes


def expansion_names(nonsingles):
    """{idExpansion: Cardmarket's expansion name}, read off its booster
    products: "Abyss Eye Booster" -> "Abyss Eye". The shortest such name
    wins, so "Mega Evolution Enhanced Booster" doesn't shadow "Mega Evolution
    Booster"; "X Booster Box" is used when a set has no plain booster.
    Expansions with neither are left out, except those in
    UNBOXED_EXPANSIONS."""
    plain, boxes = {}, {}
    for p in nonsingles:
        exp, name = p.get("idExpansion"), p.get("name") or ""
        for pattern, found in ((r"(.+?) Booster", plain), (r"(.+?) Booster Box", boxes)):
            m = re.fullmatch(pattern, name)
            if m and exp is not None and len(m.group(1)) < len(found.get(exp, m.group(1) + "?")):
                found[exp] = m.group(1)
    return {**UNBOXED_EXPANSIONS, **boxes, **plain}


def products_by_place(set_name, set_cards, products, expansions):
    """{card_id: idProduct} for a set TCGdex doesn't have yet (Aura Seeker,
    weeks after it came out), from `set_cards`, every card of it in number
    order: Cardmarket adds a set's products in that order too. Only for an
    expansion of the set's name with exactly as many products, at least nine
    in ten of them starting with the same letters as the card in their
    place; the odd one that doesn't is left out."""
    for exp in [e for e, name in expansions.items() if name.casefold() == set_name.casefold()]:
        listed = sorted((p for p in products if p.get("idExpansion") == exp
                         and p.get("idProduct") is not None), key=lambda p: p["idProduct"])
        if not listed or len(listed) != len(set_cards):
            continue
        # Four letters, as the two word some names differently: "Fight
        # Arena" and "Fighting Arena", "Sceptile ex" and "Sceptile".
        same = {c.card_id: p["idProduct"] for c, p in zip(set_cards, listed)
                if sort_key(c.name_en or c.name)[0][:4] == sort_key(p.get("name") or "")[0][:4] != ""}
        if len(same) >= 0.9 * len(listed):
            return same
    return {}


def sort_key(text):
    """Ignoring case and accents, so "Poké Pad" sorts with "Poke..."."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return plain.casefold(), text


def _foil_name(foil):
    """TCGdex's reverse holo pattern as a name: "loveball" -> "Love Ball",
    "team-rocket" -> "Team Rocket"; None (not recorded) -> "Ball"."""
    if not foil:
        return "Ball"
    if foil == "pokeball":
        return "Poké Ball"
    if foil.endswith("ball"):
        foil = foil[:-4] + " ball"
    return foil.replace("-", " ").title()


def card_variants(tcgdex_card):
    """[(finish key, finish name, Cardmarket idProduct or None), ...] for
    each print of a TCGdex card with reverse holos -- the normal print, then
    the reverses -- read off its `variants_detailed`, where every print has
    its own Cardmarket product (M2a's reverses are in Cardmarket's separate
    "MEGA Dream ex: Additionals" expansion). [] for a card with only one
    print, or whose reverses can't be told apart."""
    detailed = (tcgdex_card or {}).get("variants_detailed") or []
    reverses = [v for v in detailed if v.get("type") == "reverse"]
    if not reverses:
        return []

    def cm_id(v):
        return ((v or {}).get("thirdParty") or {}).get("cardmarket")
    normal = next((v for v in detailed if v.get("type") == "normal"), None)
    found = [(FINISH_NORMAL, "Normal", cm_id(normal) or product_id(tcgdex_card))]
    for v in reverses:
        if v.get("foil") == "energy":
            found.append((FINISH_ENERGY, "Energy Reverse Holo", cm_id(v)))
        else:
            found.append((FINISH_BALL, f"{_foil_name(v.get('foil'))} Reverse Holo", cm_id(v)))
    keys = [key for key, _, _ in found]
    return found if len(keys) == len(set(keys)) else []


def money(value):
    return None if value in (None, "") else Decimal(str(value))


# Before a reverse holo's name at the end of its price's title; value_history.py reads it.
PRINT_NOTE = "; print: "


def describe(row):
    text = "Cheapest copy on Cardmarket (any language or condition)"
    trend = money(row.get("trend"))
    return f"{text}; trend EUR {trend:.2f}" if trend else text


class Cardmarket(Marketplace):
    id = "cardmarket"
    name = "Cardmarket"
    languages = None       # English and Japanese prints both have products
    min_interval = 0.2     # TCGdex, one request per card
    price_guide = True

    def price_guide_rows(self, ctx):
        """{idProduct: price guide row}, downloaded once per run (~15 MB)."""
        if "guide" not in ctx.state:
            data = ctx.fetch(PRICE_GUIDE_URL, as_json=True, timeout=120)
            ctx.state["guide"] = {row["idProduct"]: row for row in data.get("priceGuides", [])
                                  if row.get("idProduct") is not None}
            ctx.debug(f"price guide from {data.get('createdAt')}: {len(ctx.state['guide'])} products")
        return ctx.state["guide"]

    def product_fixes(self, ctx, lang):
        """product_fixes() for TCGdex language `lang`. Cardmarket's product
        list (~14 MB) is downloaded once per run, and only for a language
        with mislinked expansions."""
        if lang not in MISLINKED_EXPANSIONS:
            return {}
        key = ("fixes", lang)
        if key not in ctx.state:
            data = ctx.fetch(PRODUCTS_URL, as_json=True, timeout=120)
            ctx.state[key] = product_fixes(data.get("products", []), lang)
            if not ctx.state[key]:
                ctx.log(f"Cardmarket's {lang} expansions {MISLINKED_EXPANSIONS[lang]} no longer "
                        "line up, so TCGdex's links to them are left as they are")
        return ctx.state[key]

    def product_by_place(self, card, ctx):
        """products_by_place's product for a card TCGdex gives none, or None.
        Cardmarket's product lists are downloaded once per run, if needed."""
        key = ("by place", card.set_id, card.language)
        if key not in ctx.state:
            whole = ctx.state.get("whole_sets", {}).get((card.set_id, card.language))
            ctx.state[key] = {}
            if whole:
                if "products" not in ctx.state:
                    ctx.state["products"] = [ctx.fetch(url, as_json=True, timeout=120).get("products", [])
                                             for url in (PRODUCTS_URL, NONSINGLES_URL)]
                products, nonsingles = ctx.state["products"]
                ctx.state[key] = products_by_place(card.set_name, whole, products,
                                                   expansion_names(nonsingles))
                if ctx.state[key]:
                    ctx.log(f"{card.set_name}: cards TCGdex doesn't link to Cardmarket are matched "
                            "by their place in Cardmarket's list of the set")
        return ctx.state[key].get(card.card_id)

    def search_set(self, cards, ctx):
        self.price_guide_rows(ctx)  # if the download fails, fail the set once, not every card
        for lang in {c.tcgdex_lang or "en" for c in cards}:
            self.product_fixes(ctx, lang)
        return super().search_set(cards, ctx)

    def search(self, card, ctx):
        url = TCGDEX_CARD_URL.format(lang=urllib.parse.quote(card.tcgdex_lang or "en"),
                                     card_id=urllib.parse.quote(card.card_id))
        try:
            tcgdex_card = ctx.fetch(url, as_json=True, max_age=TCGDEX_MAX_AGE)
            pid, why = product_id(tcgdex_card), None
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            tcgdex_card, pid, why = None, None, "TCGdex has no such card"
        if pid is None:
            pid = self.product_by_place(card, ctx)
        if pid is None:
            if why:
                ctx.log(f"{card.card_id}: {why}")
            else:
                ctx.debug(f"{card.card_id}: TCGdex has no Cardmarket product")
            return []
        pid = self.product_fixes(ctx, card.tcgdex_lang or "en").get(pid, pid)
        prints = [(pid, "")]
        if ctx.state.get("every_print"):  # price_search.py's price_owned: the reverse holos too
            prints += [(reverse, name) for key, name, reverse in card_variants(tcgdex_card)
                       if key != FINISH_NORMAL and reverse is not None and reverse != pid]
        return [o for o in (self.offer(card, *p, ctx) for p in prints) if o]

    def offer(self, card, pid, print_name, ctx):
        """The price guide's price for one product, or None if it has none.
        `print_name` ("Energy Reverse Holo") goes in the title's PRINT_NOTE."""
        row = self.price_guide_rows(ctx).get(pid)
        low = money((row or {}).get("low"))
        if low is None:
            return None
        return Offer(
            marketplace=self.id,
            card_id=card.card_id,
            url=PRODUCT_URL.format(id=pid),
            price=low,
            currency="EUR",
            title=describe(row) + (PRINT_NOTE + print_name if print_name else ""),
            match=MATCH_EXACT,
        )


PLUGIN = Cardmarket()
