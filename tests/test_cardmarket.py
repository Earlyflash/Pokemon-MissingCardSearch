"""Cardmarket plugin tests. The price guide rows and TCGdex pricing blocks
are real ones captured on 2026-09-22, trimmed, so no network is needed."""
import os
import sys
import unittest
import urllib.error
from decimal import Decimal
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from marketplaces import cardmarket  # noqa: E402
from marketplaces.base import MATCH_EXACT, MissingCard, SearchContext  # noqa: E402

PRICE_GUIDE = {"version": 1, "createdAt": "2026-09-22T02:48:57+0200", "priceGuides": [
    {"idProduct": 825955, "idCategory": 51, "avg": 1.04, "low": 0.13, "trend": 0.94},
    {"idProduct": 719448, "idCategory": 51, "avg": 2.1, "low": 0.49, "trend": 1.95},
    {"idProduct": 111111, "idCategory": 51, "avg": None, "low": None, "trend": None},
    {"idProduct": 907765, "idCategory": 51, "avg": 0.1, "low": 0.05, "trend": 0.08},
    {"idProduct": 908179, "idCategory": 51, "avg": 0.02, "low": 0.02, "trend": None},
]}
# M6a's Exeggcute and Alolan Exeggutor in Cardmarket's Japanese (6602) and
# Simplified Chinese (6603) 30th Celebration, from its product list.
PRODUCTS = {"products": [
    {"idProduct": 907765, "name": "Exeggcute [Hypnosis]", "idExpansion": 6602, "idMetacard": 468378},
    {"idProduct": 907766, "name": "Alolan Exeggutor [Scale Up | Mega Drain]", "idExpansion": 6602,
     "idMetacard": 465159},
    {"idProduct": 908179, "name": "Exeggcute [Hypnosis]", "idExpansion": 6603, "idMetacard": 468378},
    {"idProduct": 908180, "name": "Alolan Exeggutor [Scale Up | Mega Drain]", "idExpansion": 6603,
     "idMetacard": 465159},
    {"idProduct": 719448, "name": "Charmander", "idExpansion": 5328, "idMetacard": 1},
]}
TCGDEX = {
    "https://api.tcgdex.net/v2/en/cards/sv10-081": {
        "id": "sv10-081", "pricing": {"cardmarket": {"unit": "EUR", "idProduct": 825955}}},
    "https://api.tcgdex.net/v2/ja/cards/SV2a-006": {
        "id": "SV2a-006", "pricing": {"cardmarket": {"unit": "EUR", "idProduct": 719448}}},
    "https://api.tcgdex.net/v2/ja/cards/M6a-001": {
        "id": "M6a-001", "pricing": {"cardmarket": {"unit": "EUR", "idProduct": 908179}}},
    "https://api.tcgdex.net/v2/en/cards/sv10-001": {"id": "sv10-001", "pricing": None},
    "https://api.tcgdex.net/v2/en/cards/sv10-002": {
        "id": "sv10-002", "pricing": {"cardmarket": {"idProduct": 111111}}},
    "https://api.tcgdex.net/v2/en/cards/sv10-003": {
        "id": "sv10-003", "pricing": {"cardmarket": {"idProduct": 999999}}},
}


def card(card_id, lang="en"):
    set_id, local_id = card_id.rsplit("-", 1)
    return MissingCard(card_id, set_id, "", local_id, "", {"en": "English", "ja": "Japanese"}[lang], lang)


class FakeContext(SearchContext):
    def __init__(self, guide_error=None):
        super().__init__(cardmarket.PLUGIN)
        self.urls = []
        self.guide_error = guide_error

    def fetch(self, url, headers=None, as_json=False, timeout=30, max_age=None):
        self.urls.append(url)
        if url == cardmarket.PRICE_GUIDE_URL:
            if self.guide_error:
                raise self.guide_error
            return PRICE_GUIDE
        if url == cardmarket.PRODUCTS_URL:
            return PRODUCTS
        if url not in TCGDEX:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return TCGDEX[url]


class CardmarketTests(unittest.TestCase):
    def test_reverse_holos_too_when_asked(self):
        ctx = FakeContext()
        detail = {"pricing": {"cardmarket": {"idProduct": 825955}}, "variants_detailed": [
            {"type": "normal"}, {"type": "reverse", "foil": "energy", "thirdParty": {"cardmarket": 719448}},
            {"type": "reverse", "foil": "loveball", "thirdParty": {"cardmarket": 111111}}]}
        url = "https://api.tcgdex.net/v2/en/cards/sv10-081"
        with mock.patch.dict(TCGDEX, {url: detail}):
            self.assertEqual(len(cardmarket.PLUGIN.search(card("sv10-081"), ctx)), 1)
            ctx.state["every_print"] = True
            plain, energy = cardmarket.PLUGIN.search(card("sv10-081"), ctx)  # the Love Ball has no price
        self.assertNotIn("print:", plain.title)
        self.assertEqual((energy.price, energy.title.endswith("; trend EUR 1.95; print: Energy Reverse Holo")),
                         (Decimal("0.49"), True))

    def test_card_variants(self):
        detail = {"pricing": {"cardmarket": {"idProduct": 1}}, "variants_detailed": [
            {"type": "normal", "thirdParty": {"cardmarket": 1}},
            {"type": "reverse", "foil": "energy", "thirdParty": {"cardmarket": 2}},
            {"type": "reverse", "foil": "pokeball", "thirdParty": {"cardmarket": 3}},
        ]}
        self.assertEqual(cardmarket.card_variants(detail), [
            ("normal", "Normal", 1), ("energy", "Energy Reverse Holo", 2),
            ("ball", "Poké Ball Reverse Holo", 3)])
        detail["variants_detailed"][2]["foil"] = "team-rocket"
        self.assertEqual(cardmarket.card_variants(detail)[2][1], "Team Rocket Reverse Holo")
        detail["variants_detailed"][2]["foil"] = None
        self.assertEqual(cardmarket.card_variants(detail)[2][1], "Ball Reverse Holo")
        # Two reverses that can't be told apart, or none at all: one print.
        detail["variants_detailed"][1]["foil"] = None
        self.assertEqual(cardmarket.card_variants(detail), [])
        self.assertEqual(cardmarket.card_variants({"variants_detailed": [{"type": "holo"}]}), [])

    def test_is_a_price_guide(self):
        self.assertTrue(cardmarket.PLUGIN.price_guide)

    def test_prices_english_and_japanese_cards_from_the_guide(self):
        ctx = FakeContext()
        offers = cardmarket.PLUGIN.search_set([card("sv10-081")], ctx)
        offers += cardmarket.PLUGIN.search_set([card("SV2a-006", "ja")], ctx)
        self.assertEqual([(o.card_id, o.price, o.currency, o.match, o.url) for o in offers], [
            ("sv10-081", Decimal("0.13"), "EUR", MATCH_EXACT,
             "https://www.cardmarket.com/en/Pokemon/Products?idProduct=825955"),
            ("SV2a-006", Decimal("0.49"), "EUR", MATCH_EXACT,
             "https://www.cardmarket.com/en/Pokemon/Products?idProduct=719448"),
        ])
        self.assertIn("any language or condition", offers[0].title)
        self.assertIn("trend EUR 0.94", offers[0].title)
        self.assertIsNone(offers[0].condition)

    def test_price_guide_downloaded_once_per_run(self):
        ctx = FakeContext()
        cardmarket.PLUGIN.search_set([card("sv10-081")], ctx)
        cardmarket.PLUGIN.search_set([card("SV2a-006", "ja")], ctx)
        self.assertEqual(ctx.urls.count(cardmarket.PRICE_GUIDE_URL), 1)

    def test_product_fixes_pair_mislinked_expansions_in_order(self):
        products = PRODUCTS["products"]
        self.assertEqual(cardmarket.product_fixes(products, "ja"), {908179: 907765, 908180: 907766})
        self.assertEqual(cardmarket.product_fixes(products, "en"), {})
        # Expansions that no longer line up card for card are left alone.
        self.assertEqual(cardmarket.product_fixes(products[1:], "ja"), {})
        swapped = [dict(p, idMetacard=9) if p["idProduct"] == 907765 else p for p in products]
        self.assertEqual(cardmarket.product_fixes(swapped, "ja"), {})

    def test_m6a_links_to_the_japanese_print(self):
        ctx = FakeContext()
        [offer] = cardmarket.PLUGIN.search_set([card("M6a-001", "ja")], ctx)
        self.assertEqual((offer.price, offer.url), (
            Decimal("0.05"), "https://www.cardmarket.com/en/Pokemon/Products?idProduct=907765"))
        cardmarket.PLUGIN.search_set([card("SV2a-006", "ja")], ctx)
        self.assertEqual(ctx.urls.count(cardmarket.PRODUCTS_URL), 1)

    def test_english_cards_need_no_product_list(self):
        ctx = FakeContext()
        cardmarket.PLUGIN.search_set([card("sv10-081")], ctx)
        self.assertNotIn(cardmarket.PRODUCTS_URL, ctx.urls)

    def test_cards_without_a_product_or_a_price_are_skipped(self):
        offers = cardmarket.PLUGIN.search_set(
            [card("sv10-001"), card("sv10-002"), card("sv10-003"), card("sv10-081")], FakeContext())
        self.assertEqual([o.card_id for o in offers], ["sv10-081"])

    def test_card_unknown_to_tcgdex_is_skipped(self):
        offers = cardmarket.PLUGIN.search_set([card("sv10-999"), card("sv10-081")], FakeContext())
        self.assertEqual([o.card_id for o in offers], ["sv10-081"])

    def test_set_unknown_to_tcgdex_is_matched_by_place(self):
        cards = [MissingCard(f"M7-00{n}", "M7", "Pocket Set", f"00{n}", name, "Japanese", "ja")
                 for n, name in ((1, "Exeggcute"), (2, "Alolan Exeggutor"))]
        ctx = FakeContext()
        ctx.state["whole_sets"] = {("M7", "Japanese"): cards}
        ctx.state["products"] = [[p for p in PRODUCTS["products"] if p["idExpansion"] == 6602],
                                 [{"idExpansion": 6602, "name": "Pocket Set Booster"}]]
        offer, = cardmarket.PLUGIN.search(cards[0], ctx)
        self.assertEqual((offer.price, offer.url[-6:]), (Decimal("0.05"), "907765"))
        # Without the whole set there's nothing to place it by.
        self.assertEqual(cardmarket.PLUGIN.search(cards[0], FakeContext()), [])

    def test_price_guide_failure_fails_the_set_once(self):
        with self.assertRaises(OSError):
            cardmarket.PLUGIN.search_set([card("sv10-081")], FakeContext(OSError("offline")))


if __name__ == "__main__":
    unittest.main()
