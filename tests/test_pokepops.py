"""Pokepops plugin tests. The fixture is real products captured from the
shop's catalog search on 2026-12-24, trimmed to the fields the plugin reads,
so no network is needed."""
import copy
import json
import os
import sys
import unittest
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from marketplaces import pokepops  # noqa: E402
from marketplaces.base import MATCH_EXACT, MissingCard, SearchContext  # noqa: E402
from shopify_fake import FakeCatalogSearch  # noqa: E402


def load_fixture():
    with open(os.path.join(HERE, "fixtures", "pokepops_products.json"), encoding="utf-8") as f:
        return json.load(f)["products"]


def card(set_id, local_id, set_name=""):
    return MissingCard(f"{set_id}-{local_id}", set_id, set_name, local_id, "", "Japanese", "ja")


class FakeContext(FakeCatalogSearch, SearchContext):
    """Answers the shop's catalog search with the fixture's in-stock products."""

    def __init__(self, products=None):
        super().__init__(pokepops.PLUGIN)
        self.products = load_fixture() if products is None else products
        self.searches = []


def search(*cards, ctx=None):
    return pokepops.PLUGIN.search_set(list(cards), ctx or FakeContext())


class PokepopsTests(unittest.TestCase):
    def test_reads_the_whole_shop_once_per_run(self):
        ctx = FakeContext()
        search(card("M3", "111"), ctx=ctx)
        search(card("M2a", "246"), ctx=ctx)
        self.assertEqual(ctx.searches, [(pokepops.SHOP + "/api/ucp/mcp", "")])

    def test_set_code_tag_and_number(self):
        [offer] = search(card("M3", "111"))
        self.assertEqual((offer.price, offer.currency, offer.match, offer.condition),
                         (Decimal("24"), "GBP", MATCH_EXACT, "NM"))
        self.assertTrue(offer.url.startswith("https://pokepops.cards/products/"))
        self.assertEqual(len(search(card("M2a", "246"))), 1)

    def test_code_and_name_in_one_tag(self):
        self.assertEqual(len(search(card("M5", "093"))), 1)

    def test_promo_number(self):
        self.assertEqual(len(search(card("SV-P", "216"))), 1)

    def test_set_name_when_there_is_no_code(self):
        self.assertEqual(len(search(card("PCG8", "053"))), 1)

    def test_other_set_or_number_does_not_match(self):
        self.assertEqual(search(card("M2", "246"), card("M2a", "111"), card("neo2", "039")), [])

    def test_only_japanese_cards(self):
        product = dict(load_fixture()[0], tags=["111/080", "M3", "Nihil Zero"])
        self.assertIsNone(pokepops.parse_product(product))

    def test_sold_out_listing_is_skipped(self):
        products = copy.deepcopy(load_fixture())
        for p in products:
            for v in p["variants"]:
                v["available"] = False
        self.assertEqual(search(card("M3", "111"), ctx=FakeContext(products)), [])


if __name__ == "__main__":
    unittest.main()
