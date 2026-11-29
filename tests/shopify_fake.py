"""A stand-in for Shopify's catalog search (search_catalog) in plugin
tests: it answers every search with all the in-stock products of a
products.json-shaped fixture, in the shape the real search returns
(prices in pence, descriptions as plain text), so the tests exercise each
plugin's own matching rather than the shop's ranking."""
import re
from decimal import Decimal


def to_ucp(product):
    """A storefront products.json product as search_catalog returns it."""
    names = [o.get("name") for o in product.get("options") or []]
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", product.get("body_html") or "")).strip()
    return {
        "id": f"gid://shopify/Product/{product.get('id')}", "title": product.get("title"),
        "handle": product.get("handle"), "tags": list(product.get("tags") or []),
        "description": {"html": text},
        "options": [{"name": n} for n in names],
        "variants": [{"id": f"gid://shopify/ProductVariant/{v.get('id')}", "title": v.get("title"),
                      "sku": v.get("sku"),
                      "price": {"amount": int(Decimal(str(v["price"])) * 100), "currency": "GBP"},
                      "availability": {"available": bool(v.get("available"))},
                      "options": [{"name": n, "label": v.get(f"option{i}")}
                                  for i, n in enumerate(names, 1) if n]}
                     for v in product.get("variants") or []]}


class FakeCatalogSearch:
    """Mix into a SearchContext with `self.products` (products.json rows).
    Every search is recorded in `self.searches` as (url, query)."""

    def post_json(self, url, payload, timeout=30):
        self.searches = getattr(self, "searches", [])
        self.searches.append((url, payload["params"]["arguments"]["catalog"]["query"]))
        hits = [to_ucp(p) for p in self.products if any(v.get("available") for v in p.get("variants") or [])]
        return {"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": {
            "products": hits, "pagination": {"has_next_page": False}}}}
