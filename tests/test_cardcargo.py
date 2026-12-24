"""CardCargo plugin tests. The fixture is real products captured from
CardCargo's Japanese singles collection JSON on 2026-09-22, trimmed to the
fields the plugin reads, so no network is needed."""
import json
import os
import sys
import unittest
from decimal import Decimal
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from marketplaces import cardcargo  # noqa: E402
sys.path.insert(0, HERE)
from shopify_fake import FakeCatalogSearch  # noqa: E402
from marketplaces.base import MATCH_EXACT, MissingCard, SearchContext  # noqa: E402


def load_products():
    with open(os.path.join(HERE, "fixtures", "cardcargo_products.json"), encoding="utf-8") as f:
        return json.load(f)["products"]


def card(set_id, set_name, local_id):
    return MissingCard(f"{set_id}-{local_id}", set_id, set_name, local_id, "", "Japanese", "ja")


class FakeContext(FakeCatalogSearch, SearchContext):
    """Answers the shop's catalog search with the fixture's in-stock products."""

    def __init__(self, products=None):
        super().__init__(cardcargo.PLUGIN)
        self.products = load_products() if products is None else products
        self.searches = []


def search(*cards, ctx=None):
    return cardcargo.PLUGIN.search_set(list(cards), ctx or FakeContext())


class ParseTests(unittest.TestCase):
    def test_title(self):
        self.assertEqual(cardcargo.parse_title("(#173/165) Pikachu - Holo [SV2a: Pokemon Card 151 (JPN)]"),
                         {"number": "173", "promo": None, "set_name": "SV2a: Pokemon Card 151",
                          "set_code": "SV2a", "set_short": "Pokemon Card 151"})

    def test_promo_number(self):
        parsed = cardcargo.parse_title("(#152/S-P) Crobat V - Normal [Sword & Shield (JPN)]")
        self.assertEqual((parsed["number"], parsed["promo"]), ("152", "S-P"))

    def test_pokedex_number_is_not_a_card_number(self):
        self.assertIsNone(cardcargo.parse_title("(#NO. 008) Wartortle - Normal [Southern Islands (JPN)]")["number"])

    def test_unrecognised_title(self):
        self.assertIsNone(cardcargo.parse_title("Booster Box"))


class CatalogueTests(unittest.TestCase):
    def test_searches_the_set_code_and_name(self):
        ctx = FakeContext()
        search(card("M2a", "MEGA Dream ex", "218"), ctx=ctx)
        self.assertEqual([q for _, q in ctx.searches], ['M2a', 'MEGA Dream ex'])
        self.assertEqual(ctx.searches[0][0], cardcargo.SHOP + "/api/ucp/mcp")


class MatchingTests(unittest.TestCase):
    def test_english_card_without_jpn_never_matches(self):
        # The search finds the shop's English cards too; Japanese ones end "(JPN)".
        self.assertIsNone(cardcargo.parse_title("(#136/128) Drifloon - Holo [30th Celebration]"))

    def test_set_name_and_number(self):
        [offer] = search(card("M2a", "MEGA Dream ex", "218"))
        self.assertEqual(offer.match, MATCH_EXACT)
        self.assertEqual(offer.price, Decimal("1.49"))
        self.assertEqual(offer.currency, "GBP")
        self.assertEqual(offer.condition, "NM")
        self.assertIsNone(offer.grade)
        self.assertEqual(offer.url, "https://cardcargo.com/products/"
                                    "218-193-counter-gain-holo-mega-dream-ex-jpn?variant=54904386847059")

    def test_sold_out_listing_is_skipped(self):
        self.assertEqual(search(card("M2a", "MEGA Dream ex", "240")), [])

    def test_one_offer_per_copy_in_stock(self):
        offers = search(card("SV7", "Stellar Miracle", "112"))
        self.assertEqual(sorted((o.condition, o.price) for o in offers),
                         [("LP", Decimal("3.39")), ("NM", Decimal("3.99"))])
        self.assertEqual(len({o.url for o in offers}), 2)

    def test_set_name_without_or_with_code_prefix(self):
        for set_name in ("Pokemon Card 151", "Pokémon Card 151", "SV2a: Pokemon Card 151"):
            [offer] = search(card("sv2a-other", set_name, "173"))
            self.assertEqual(offer.price, Decimal("25.99"), set_name)

    def test_code_prefix_matches_set_id(self):
        [offer] = search(card("SV11B", "Black Bolt (JP)", "161"))
        self.assertEqual(offer.price, Decimal("4.99"))

    def test_same_number_in_another_set_does_not_match(self):
        offers = search(card("SV4a", "Shiny Treasure ex", "209"))
        self.assertEqual([o.url.split("?")[0].rsplit("/", 1)[1] for o in offers],
                         ["209-190-rellor-holo-shiny-treasure-ex-jpn"])
        self.assertEqual(search(card("SV4a", "Shiny Treasure ex", "210")), [])

    def test_promo_matches_on_promo_code(self):
        [offer] = search(card("S-P", "Sword & Shield Promos", "152"))
        self.assertEqual(offer.price, Decimal("3.99"))
        # ...and not the main Sword & Shield set's card 152.
        self.assertEqual(search(card("S1W", "Sword & Shield", "152")), [])

    def test_pokedex_numbered_listing_never_matches(self):
        self.assertEqual(search(card("si1", "Southern Islands", "8")), [])

    def test_graded_copy_is_labelled(self):
        products = [{"id": 1, "handle": "psa", "title": "(#218/193) Counter Gain - Holo PSA 10 [MEGA Dream ex (JPN)]",
                     "variants": [{"id": 2, "title": "Near mint / NM: #1", "option1": "Near mint",
                                   "price": "20.00", "available": True}]}]
        [offer] = search(card("M2a", "MEGA Dream ex", "218"), ctx=FakeContext(products))
        self.assertEqual(offer.grade, "PSA 10")


class MisspelledSetTests(unittest.TestCase):
    def matches(self, title, set_id, set_name, number):
        wanted = MissingCard(f"{set_id}-{number}", set_id, set_name, number, "", "Japanese", "ja")
        return cardcargo.matches(cardcargo.parse_title(title), wanted)

    def test_set_name_one_letter_out(self):
        title = "(#108/076) Raikou ex - Holo [Storm Esmeralda (JPN)]"
        self.assertTrue(self.matches(title, "M6", "Storm Emeralda", "108"))
        self.assertFalse(self.matches(title, "M6", "Storm Emeralda", "107"))

    def test_mega_expansion_before_the_set_name(self):
        title = "(#110/103) Morpeko - Holo [MEGA Expansion 30th Celebration (JPN)]"
        self.assertTrue(self.matches(title, "M6a", "30th Celebration", "110"))
        self.assertFalse(self.matches(title, "M2", "Inferno X", "110"))

    def test_another_sets_name_is_not_a_misspelling(self):
        self.assertFalse(self.matches("(#001/060) Weedle - Normal [Collection X (JPN)]", "XY1b", "Collection Y", "001"))

    def test_one_letter_out(self):
        for a, b, wanted in (("abcd", "abxcd", True), ("abcd", "abcx", True), ("abcd", "abcde", True),
                             ("abcd", "abcd", False), ("abcd", "axxd", False), ("abcd", "abcdef", False),
                             ("part 1", "part 2", False)):
            self.assertEqual((cardcargo.one_letter_out(a, b), cardcargo.one_letter_out(b, a)), (wanted, wanted), (a, b))


if __name__ == "__main__":
    unittest.main()
