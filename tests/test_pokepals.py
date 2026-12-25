"""PokePals plugin tests. The fixture is real products captured from the
shop's catalog search on 2026-12-24, trimmed to the fields the plugin reads,
so no network is needed."""
import copy
import io
import json
import os
import sys
import unittest
import urllib.error
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from marketplaces import pokepals  # noqa: E402
from marketplaces.base import MATCH_EXACT, MissingCard, SearchContext  # noqa: E402
from marketplaces.shopify_ucp import UCPError  # noqa: E402
from shopify_fake import FakeCatalogSearch  # noqa: E402


def load_fixture():
    with open(os.path.join(HERE, "fixtures", "pokepals_products.json"), encoding="utf-8") as f:
        return json.load(f)["products"]


def card(set_id, local_id, set_name=""):
    return MissingCard(f"{set_id}-{local_id}", set_id, set_name, local_id, "", "Japanese", "ja")


class FakeContext(FakeCatalogSearch, SearchContext):
    """Answers the shop's catalog search with the fixture's in-stock products."""

    def __init__(self, products=None):
        super().__init__(pokepals.PLUGIN)
        self.products = load_fixture() if products is None else products
        self.searches = []


def search(*cards, ctx=None):
    return pokepals.PLUGIN.search_set(list(cards), ctx or FakeContext())


class PokePalsTests(unittest.TestCase):
    def test_one_search_for_every_set(self):
        ctx = FakeContext()
        search(card("M3", "112", "Nihil Zero"), ctx=ctx)
        search(card("M1S", "091", "Mega Symphonia"), ctx=ctx)
        self.assertEqual([q for _, q in ctx.searches], ["Pokemon Japan"])

    def test_a_refused_search_isnt_tried_again_for_the_next_set(self):
        ctx, asked = FakeContext(), []

        def refuse(url, payload, timeout=30):
            asked.append(url)
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", None, io.BytesIO())
        ctx.post_json = refuse
        for wanted in (card("M3", "112"), card("M1S", "091")):
            with self.assertRaises(UCPError):
                search(wanted, ctx=ctx)
        self.assertEqual(len(asked), 1)

    def test_set_tag_and_number(self):
        [offer] = search(card("M3", "112"))
        self.assertEqual((offer.price, offer.currency, offer.match, offer.condition),
                         (Decimal("15.99"), "GBP", MATCH_EXACT, "NM"))
        self.assertTrue(offer.url.startswith("https://pokepals.co.uk/products/"))
        self.assertEqual(offer.title, "Mega Clefable ex - 112/080 [M3 - 112/080]")

    def test_other_title_formats(self):
        for wanted in (card("M1S", "091"), card("M2a", "216"), card("SV2a", "170"), card("SV11W", "051")):
            self.assertEqual(len(search(wanted)), 1, wanted.card_id)

    def test_english_card_does_not_match(self):
        # Chandelure 137/128 is English 30th Celebration, not M6a's Charizard.
        self.assertEqual(search(card("M6a", "137", "30th Celebration")), [])

    def test_only_japanese_variants(self):
        products = copy.deepcopy(load_fixture())
        products[0]["variants"][0]["option2"] = "English"
        self.assertEqual(search(card("M3", "112"), ctx=FakeContext(products)), [])

    def test_unusual_printing_is_in_the_title(self):
        products = copy.deepcopy(load_fixture())
        products[0]["variants"][0]["option3"] = "1st Edition"
        [offer] = search(card("M3", "112"), ctx=FakeContext(products))
        self.assertTrue(offer.title.endswith("(1st Edition)"))

    def test_other_set_or_number_does_not_match(self):
        self.assertEqual(search(card("M3", "091"), card("M2", "112")), [])

    def test_sold_out_listing_is_skipped(self):
        products = copy.deepcopy(load_fixture())
        for p in products:
            for v in p["variants"]:
                v["available"] = False
        self.assertEqual(search(card("M3", "112"), ctx=FakeContext(products)), [])


if __name__ == "__main__":
    unittest.main()
