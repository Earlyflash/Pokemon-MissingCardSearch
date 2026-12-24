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
import urllib.error
from decimal import Decimal

AGENT_PROFILE = "https://pokepaul.pages.dev/ucp-agent.json"
PAGE_SIZE = 250   # the most search_catalog returns in one request
MAX_PAGES = 20    # safety stop for one query
MAX_RESULTS = 1000  # where Shopify ends any one search (NMD Collectables, 2026-12-24)
# Answers that Shopify sometimes gives a good search, and that the same
# search a few seconds later doesn't get: "422 Unprocessable Entity" (one set
# in four shops on 2026-11-29) and "503 Service Unavailable" (Total Cards,
# on the second page of a long result, in three runs of four on 2026-11-29).
RETRY_CODES = {422, 503}
RETRIES = 2
RETRY_WAIT = 5  # seconds


class UCPError(Exception):
    """search_catalog answered with an error instead of results."""


def _detail(error):
    """The start of an error's body, if it's text (a 503 comes gzipped,
    which doesn't decode)."""
    try:
        return error.read(300).decode("utf-8")
    except Exception:  # noqa: BLE001 -- the status is enough
        return ""


def _call(ctx, shop, payload):
    """POST one search, retrying a 422 or 503 (see RETRY_CODES)."""
    for attempt in range(RETRIES + 1):
        try:
            return ctx.post_json(shop + "/api/ucp/mcp", payload)
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_CODES or attempt == RETRIES:
                detail = _detail(e)
                raise UCPError(f"search_catalog: HTTP {e.code}" + (f" ({detail})" if detail else "")) from e
            ctx.debug(f"search_catalog: {e.code}, trying again in {RETRY_WAIT}s")
            ctx._sleep(RETRY_WAIT)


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
        reply = _call(ctx, shop, {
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


def set_queries(cards):
    """What to search a shop for to find one set's cards: its TCGdex set id
    ("M2a", which most titles or tags carry as a code) and its name ("MEGA
    Dream ex"), since shops label sets one way or the other."""
    queries = []
    for q in (cards[0].set_id, cards[0].set_name):
        if q and q.lower() not in (x.lower() for x in queries):
            queries.append(q)
    return queries


def mentions(query):
    """keep_going for search_catalog: carry on paging while a page has a
    product whose title, tags or description contains `query`, as results
    drift to other sets once the ones that do run out."""
    q = query.lower()

    def keep_going(page):
        return any(q in " ".join([p.get("title") or "", " ".join(p.get("tags") or []),
                                  (p.get("description") or {}).get("html") or ""]).lower()
                   for p in page)
    return keep_going


def _int_id(gid):
    n = numeric_id(gid)
    return int(n) if n.isdigit() else n


def as_storefront(product):
    """A search_catalog product in the shape of the storefront's
    products.json, which the plugins were written against: numeric ids,
    tags, body_html, options by name, and per variant its price as a string
    in pounds, its SKU, its stock flag and option1..option3."""
    names = [o.get("name") for o in product.get("options") or []]
    variants = []
    for v in product.get("variants") or []:
        p = price(v)
        row = {"id": _int_id(v.get("id")), "title": v.get("title"), "sku": v.get("sku"),
               "price": None if p is None else str(p), "available": in_stock(v)}
        for i, name in enumerate(names[:3], 1):
            row[f"option{i}"] = option(v, name) if name else None
        variants.append(row)
    return {"id": _int_id(product.get("id")), "title": product.get("title") or "",
            "handle": product.get("handle") or "", "tags": list(product.get("tags") or []),
            "body_html": (product.get("description") or {}).get("html") or "",
            "options": [{"name": n} for n in names], "variants": variants}


def search_products(ctx, shop, queries, **options):
    """Every in-stock product `shop` finds for any of `queries`, once each,
    as as_storefront() records. `options` (country, currency) go to
    search_catalog."""
    out, seen = [], set()
    for query in queries:
        for product in search_catalog(ctx, shop, query, keep_going=mentions(query), **options):
            if product.get("id") not in seen:
                seen.add(product.get("id"))
                out.append(as_storefront(product))
    return out


def whole_shop(ctx, shop, **options):
    """Every in-stock product in a small shop, as as_storefront() records:
    an empty search finds them all. Shopify stops any search at MAX_RESULTS,
    so a shop with more in stock has to be searched set by set instead."""
    products = search_products(ctx, shop, [""], **options)
    if len(products) >= MAX_RESULTS:
        ctx.log(f"the shop has {MAX_RESULTS} or more products in stock, so some weren't read; "
                "search it set by set instead (see shopify_ucp.whole_shop)")
    return products
