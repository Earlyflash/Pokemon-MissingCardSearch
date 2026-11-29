"""Tests for marketplaces/shopify_ucp.py, Shopify's catalog search."""
import io
import os
import sys
import unittest
import urllib.error
from email.message import Message

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from marketplaces import shopify_ucp  # noqa: E402
from marketplaces.base import Marketplace, MissingCard, SearchContext  # noqa: E402


class Shop(Marketplace):
    id = "shop"


def reply(products, more=False):
    return {"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": {
        "products": products, "pagination": {"has_next_page": more, "cursor": "next" if more else None}}}}


def product(title, tags=(), available=True):
    return {"id": "gid://shopify/Product/7", "title": title, "handle": "h", "tags": list(tags),
            "description": {"html": "Card is in NM condition."},
            "options": [{"name": "Language"}, {"name": "Condition"}],
            "variants": [{"id": "gid://shopify/ProductVariant/9", "title": "Japanese / NM", "sku": "POKJPSC-1",
                          "price": {"amount": 1299, "currency": "GBP"},
                          "availability": {"available": available},
                          "options": [{"name": "Condition", "label": "NM"},
                                      {"name": "Language", "label": "Japanese"}]}]}


class Context(SearchContext):
    def __init__(self, answers):
        super().__init__(Shop(), sleep=self.slept)
        self.answers, self.queries, self.sleeps = list(answers), [], []

    def slept(self, seconds):
        self.sleeps.append(seconds)

    def post_json(self, url, payload, timeout=30):
        self.queries.append(payload["params"]["arguments"]["catalog"]["query"])
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def http_error(code):
    return urllib.error.HTTPError("https://shop/api/ucp/mcp", code, "", Message(), io.BytesIO(b"nope"))


class SearchTests(unittest.TestCase):
    def test_a_422_is_tried_again(self):
        ctx = Context([http_error(422), reply([product("A")])])
        self.assertEqual(len(shopify_ucp.search_catalog(ctx, "https://shop", "m2a")), 1)
        self.assertEqual(ctx.sleeps, [shopify_ucp.RETRY_WAIT])

    def test_a_422_that_keeps_coming_is_an_error(self):
        ctx = Context([http_error(422)] * (shopify_ucp.RETRIES + 1))
        with self.assertRaisesRegex(shopify_ucp.UCPError, "HTTP 422.*nope"):
            shopify_ucp.search_catalog(ctx, "https://shop", "m2a")

    def test_a_503_is_tried_again(self):
        ctx = Context([http_error(503), reply([product("A")])])
        self.assertEqual(len(shopify_ucp.search_catalog(ctx, "https://shop", "m2a")), 1)
        self.assertEqual(ctx.sleeps, [shopify_ucp.RETRY_WAIT])

    def test_other_errors_are_not_retried(self):
        ctx = Context([http_error(500)])
        with self.assertRaisesRegex(shopify_ucp.UCPError, "HTTP 500"):
            shopify_ucp.search_catalog(ctx, "https://shop", "m2a")
        self.assertEqual(ctx.sleeps, [])

    def test_search_products_runs_each_query_and_drops_repeats(self):
        ctx = Context([reply([product("Mega Dream ex 001")]), reply([product("Mega Dream ex 001")])])
        cards = [MissingCard("M2a-001", "M2a", "MEGA Dream ex", "001", "", "Japanese", "ja")]
        found = shopify_ucp.search_products(ctx, "https://shop", shopify_ucp.set_queries(cards))
        self.assertEqual(ctx.queries, ["M2a", "MEGA Dream ex"])
        self.assertEqual(len(found), 1)

    def test_paging_stops_once_a_page_does_not_mention_the_query(self):
        ctx = Context([reply([product("m2a 001")], more=True), reply([product("m2 050")], more=True),
                       reply([product("m2a 002")])])
        found = shopify_ucp.search_catalog(ctx, "https://shop", "m2a", keep_going=shopify_ucp.mentions("m2a"))
        self.assertEqual(len(found), 2)
        self.assertEqual(len(ctx.queries), 2)


class StorefrontShapeTests(unittest.TestCase):
    def test_as_storefront(self):
        row = shopify_ucp.as_storefront(product("Pikachu", tags=["M2A"]))
        self.assertEqual(row["id"], 7)
        self.assertEqual(row["tags"], ["M2A"])
        self.assertEqual(row["body_html"], "Card is in NM condition.")
        self.assertEqual(row["options"], [{"name": "Language"}, {"name": "Condition"}])
        # option1..n follow the product's option order, whatever order the variant lists them in.
        self.assertEqual(row["variants"], [{"id": 9, "title": "Japanese / NM", "sku": "POKJPSC-1",
                                            "price": "12.99", "available": True, "option1": "Japanese", "option2": "NM"}])


if __name__ == "__main__":
    unittest.main()
