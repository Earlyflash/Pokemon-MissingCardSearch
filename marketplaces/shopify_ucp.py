"""
Shopify's catalog search, which every Shopify shop serves at
/api/ucp/mcp as the search_catalog tool of the Universal Commerce Protocol
(https://ucp.dev). It searches the whole shop by text and can return only
the listings in stock, up to 250 a request. That beats reading a shop's
products.json collection pages: those list every sold-out product too, and
reading all of them overnight brings on Shopify's 429s (Japan2UK's 88 pages
took about 5 hours on 2026-11-27..29, mostly waiting).

The shop fetches the agent profile named in each request before it answers.
publish.sh uploads ours (site/ucp-agent.json) to the Cloudflare Pages site;
UCP_AGENT_PROFILE overrides where it is.

A product comes back as
    {"id": "gid://shopify/Product/1", "title": ..., "url": ..., "handle": ...,
     "variants": [{"id": "gid://shopify/ProductVariant/2",
                   "price": {"amount": 249, "currency": "GBP"},   # minor units
                   "availability": {"available": true},
                   "options": [{"name": "Condition", "label": "Mint"}]}]}
"""
import os
from decimal import Decimal

AGENT_PROFILE = "https://pokepaul.pages.dev/ucp-agent.json"
PAGE_SIZE = 250   # the most search_catalog returns in one request
MAX_PAGES = 20    # safety stop for one query


class UCPError(Exception):
    """search_catalog answered with an error instead of results."""


def search_catalog(ctx, shop, query, keep_going=None, available=True, country="GB", currency="GBP"):
    """Every product `shop` (e.g. "https://www.japan2uk.com") finds for
    `query`, in stock only unless available=False, following the result
    pages. Results are ranked by relevance, so `keep_going(products)`, if
    given, is asked after each page and paging stops when it returns False
    (e.g. once a page holds nothing from the set being searched)."""
    profile = os.environ.get("UCP_AGENT_PROFILE") or AGENT_PROFILE
    products, cursor = [], None
    for _ in range(MAX_PAGES):
        catalog = {"query": query, "filters": {"available": available},
                   "pagination": {"limit": PAGE_SIZE},
                   "context": {"address_country": country, "currency": currency}}
        if cursor:
            catalog["pagination"]["cursor"] = cursor
        reply = ctx.post_json(shop + "/api/ucp/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "search_catalog",
                       "arguments": {"meta": {"ucp-agent": {"profile": profile}}, "catalog": catalog}}})
        if "error" in reply:
            err = reply["error"]
            detail = (err.get("data") or {}).get("content") or ""
            raise UCPError(f"search_catalog: {err.get('message')}" + (f" ({detail})" if detail else ""))
        result = reply.get("result") or {}
        found = result.get("structuredContent") or {}
        if result.get("isError") or "products" not in found:
            text = " ".join(c.get("text", "") for c in result.get("content") or [])
            raise UCPError(f"search_catalog: no results ({text[:200] or 'empty reply'})")
        page = found["products"]
        products.extend(page)
        pagination = found.get("pagination") or {}
        if not page or not pagination.get("has_next_page") or not pagination.get("cursor"):
            break
        if keep_going is not None and not keep_going(page):
            break
        cursor = pagination["cursor"]
    return products


def price(variant):
    """The variant's price as a Decimal in major units (249 -> 2.49), or None."""
    amount = (variant.get("price") or {}).get("amount")
    return None if amount is None else Decimal(amount) / 100


def in_stock(variant):
    return bool((variant.get("availability") or {}).get("available"))


def option(variant, name):
    """The label of the variant's `name` option (e.g. "Condition"), or None."""
    for opt in variant.get("options") or []:
        if (opt.get("name") or "").lower() == name.lower():
            return opt.get("label")
    return None


def numeric_id(gid):
    """'gid://shopify/ProductVariant/63875489137017' -> '63875489137017'."""
    return str(gid or "").rsplit("/", 1)[-1]
