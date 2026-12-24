"""
Prices for the set overview (missing_cards.html)
------------------------------------------------
Each missing card on the overview page shows three prices from
price_search.py's last run, for pricing a card quickly at a card show:

- **Pulse**: PulseAPI's UK market price (price_guide.csv), greyed out when
  it's the last one PulseAPI sent rather than tonight's.
- **CM**: Cardmarket's trend price, converted with the rate that run used,
  or its cheapest-copy "from" price when the price file has no trend
  (price_guide.csv).
- **Low**: the cheapest ungraded listing any shop had (offers.csv).

Spare cards (the overview's Spares section) only get the Pulse price, from
spare_prices.csv, which price_search.py writes in the same format as
price_guide.csv.

The prices go in the page as one JSON block (see prices_block) that the
page's script spreads over the cards. missing_cards.py fills it from
whatever CSVs are there when it writes the page, and price_search.py
replaces just that block once it has fresh prices (see refresh_html), so
the page doesn't have to be rebuilt from a RareCandy export to update them.
"""
import concurrent.futures
import csv
import datetime
import json
import os
import re
import urllib.request
from decimal import Decimal, InvalidOperation

from data_dir import pages_path

OFFERS_NAME = "offers.csv"
GUIDE_NAME = "price_guide.csv"
SPARE_PRICES_NAME = "spare_prices.csv"
BLOCK_ID = "card-prices"
# price_search.py's PulseAPI and Cardmarket prices for every card the binder
# page shows (missing_cards.py's binder_cards.csv), in price_guide.csv's format.
BINDER_PRICES_NAME = "binder_prices.csv"
# Its prices for every print of every card owned, for value_history.py.
OWNED_PRICES_NAME = "owned_prices.csv"
# PulseAPI's picture of each reverse holo in those sets, which the binder page
# shows: {"M2a|Japanese": {"4 ball": [URL, "Love Ball Reverse Holo"]}}.
REVERSE_PICTURES_NAME = "reverse_pictures.json"
# Our copies of them, in the pages folder; publish.sh uploads them too.
PICTURES_FOLDER = "card_pictures"
_BLOCK = re.compile(r'<script id="' + BLOCK_ID + r'" type="application/json">.*?</script>', re.S)
_TREND = re.compile(r"\btrend ([A-Z]{3}) ([\d.]+)")


def _rows(path):
    """(rows, price column) of a price_search.py CSV, or ([], None)."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            col = next((c for c in reader.fieldnames or [] if c.startswith("Price (")), None)
            return (list(reader), col) if col else ([], None)
    except FileNotFoundError:
        return [], None


def _money(text):
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError):
        return None


def _mtime(path):
    try:
        return datetime.datetime.fromtimestamp(os.path.getmtime(path))
    except OSError:
        return None


def _shop_names():
    """Marketplace id -> display name, from the installed plugins."""
    try:
        import marketplaces
        return {pid: p.name for pid, p in marketplaces.discover().items()}
    except Exception:  # a broken plugin shouldn't stop the page being written
        return {}


def read_card_prices(offers_path, guide_path, names=None, spares_path=None, binder_path=None):
    """{"asof": "15 Nov, 07:31" or None, "currency": "GBP",
        "cards": {card id: {"pulse": [price, url, hover], "cm": [price, url, hover],
                            "low": [price, url, hover]}}}
    from price_search.py's CSVs; a card only has the prices that were found.
    Spares (`spares_path`) only have "pulse"; the binder page's cards
    (`binder_path`, every card of the sets it shows, in price_guide.csv's
    format) have "pulse" and "cm". Prices are strings with two decimals."""
    names = _shop_names() if names is None else names
    cards, currency = {}, None

    def put(card_id, key, price, value):
        old = cards.setdefault(card_id, {}).get(key)
        if old is None or price < Decimal(old[0]):
            cards[card_id][key] = [f"{price:.2f}", *value]

    def read_guide(path):
        nonlocal currency
        rows, gcol = _rows(path)
        for r in rows:
            price = _money(r[gcol])
            if price is None:
                continue
            currency = gcol[len("Price ("):-1]
            guide_row(r, price)
        return rows

    def guide_row(r, price):
        if r["Marketplace"] == "pulseapi":
            put(r["TCGdex Card ID"], "pulse", price, [r["URL"], r["Listing Title"] or ""])
        elif r["Marketplace"] == "cardmarket":
            hover = f"Cheapest copy {currency} {price:.2f} (any language or condition)"
            m, listed = _TREND.search(r["Listing Title"] or ""), _money(r["Listed Price"])
            if m and listed and m.group(1) == r["Listed Currency"]:
                trend = (Decimal(m.group(2)) * price / listed).quantize(Decimal("0.01"))
                hover = f"Trend {m.group(1)} {m.group(2)} · {hover}"
                price = trend
            else:
                hover = f"No trend price · {hover}"
            put(r["TCGdex Card ID"], "cm", price, [r["URL"], hover])

    guide = read_guide(guide_path)
    binder = read_guide(binder_path) if binder_path else []
    spares = read_spare_prices(spares_path) if spares_path else None
    for card_id, (price, url, hover) in (spares or {}).get("cards", {}).items():
        currency = currency or spares["currency"]
        put(card_id, "pulse", Decimal(price), [url, hover])

    offers, ocol = _rows(offers_path)
    counts = {}
    for r in offers:
        price = _money(r[ocol])
        if price is None or r["Grade"]:
            continue
        currency = ocol[len("Price ("):-1]
        counts[r["TCGdex Card ID"]] = counts.get(r["TCGdex Card ID"], 0) + 1
        shop = names.get(r["Marketplace"], r["Marketplace"])
        hover = shop + (f" · {r['Condition']}" if r["Condition"] else "")
        put(r["TCGdex Card ID"], "low", price, [r["URL"], hover])
    for card_id, n in counts.items():
        if n > 1:
            cards[card_id]["low"][2] += f" · cheapest of {n} listings"

    times = [t for t in (_mtime(guide_path) if guide else None,
                         _mtime(offers_path) if offers else None,
                         _mtime(spares_path) if spares and spares["cards"] else None,
                         _mtime(binder_path) if binder else None) if t]
    return {"asof": f"{max(times):%d %b, %H:%M}" if times else None,
            "currency": currency or "GBP", "cards": cards}


def read_spare_prices(path):
    """{"asof": "15 Nov, 07:31" or None, "currency": "GBP",
        "cards": {card id: [price, url, hover]}}: each spare's PulseAPI price
    from price_search.py's spare_prices.csv, the lowest where a card has
    several (one per finish), or no cards if there's no file yet."""
    rows, col = _rows(path)
    cards = {}
    for r in rows:
        price = _money(r[col])
        if price is None or r["Marketplace"] != "pulseapi":
            continue
        old = cards.get(r["TCGdex Card ID"])
        if old is None or price < Decimal(old[0]):
            cards[r["TCGdex Card ID"]] = [f"{price:.2f}", r["URL"], r["Listing Title"] or ""]
    when = _mtime(path) if cards else None
    return {"asof": f"{when:%d %b, %H:%M}" if when else None,
            "currency": col[len("Price ("):-1] if col else "GBP", "cards": cards}


def read_reverse_pictures(folder):
    """REVERSE_PICTURES_NAME from `folder`, or {} if it isn't there yet."""
    try:
        with open(os.path.join(folder, REVERSE_PICTURES_NAME), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_reverse_pictures(folder, found):
    """Add `found` (sets' pictures, as above) to the file, keeping what it
    has for sets that weren't read this time or came back with none."""
    data = {**read_reverse_pictures(folder), **{k: v for k, v in found.items() if v}}
    path = os.path.join(folder, REVERSE_PICTURES_NAME)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=0, sort_keys=True)
    os.replace(tmp, path)


def cache_reverse_pictures(folder, wanted, fetch=None):
    """read_reverse_pictures for the sets in `wanted` ("M2a|Japanese"), with
    each URL swapped for our own copy's address from the pages folder. A
    picture is downloaded the first time only: after that the copy is used
    (delete it to have it fetched again). One that can't be downloaded is
    left out, and tried again next time. `fetch` is for the tests."""
    fetch = fetch or _fetch_picture
    sets = {k: v for k, v in read_reverse_pictures(folder).items() if k in wanted}
    todo = {}  # file name -> URL
    for prints in sets.values():
        for url, _ in prints.values():
            name = url.split("?")[0].rsplit("/", 1)[-1]
            if re.fullmatch(r"\w[\w.-]*\.webp", name):
                todo[name] = url
    target = pages_path(folder, PICTURES_FOLDER)
    os.makedirs(target, exist_ok=True)
    have = {n for n in todo if os.path.isfile(os.path.join(target, n))}
    new = sorted(set(todo) - have)

    def get(name):
        try:
            picture = fetch(todo[name])
        except (OSError, ValueError):
            return None
        if picture[:4] != b"RIFF" or picture[8:12] != b"WEBP":
            return None
        path = os.path.join(target, name)
        with open(f"{path}.tmp", "wb") as f:
            f.write(picture)
        os.replace(f"{path}.tmp", path)
        return name

    if new:
        print(f"[pictures] Downloading {len(new)} reverse holo picture(s), kept for next time...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            got = {n for n in pool.map(get, new) if n}
        have |= got
        if len(got) < len(new):
            print(f"[pictures] {len(new) - len(got)} couldn't be downloaded; the normal print's "
                  "picture is used, and they'll be tried again next run.")
    out = {}
    for key, prints in sets.items():
        for print_key, (url, material) in prints.items():
            name = url.split("?")[0].rsplit("/", 1)[-1]
            if name in have:
                out.setdefault(key, {})[print_key] = [f"{PICTURES_FOLDER}/{name}", material]
    return out


def _fetch_picture(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as r:
        return r.read()


def prices_for(folder, binder=False):
    """read_card_prices for the CSVs in `folder` (price_search.py's default
    names), with every binder card's price too for the binder page."""
    return read_card_prices(os.path.join(folder, OFFERS_NAME), os.path.join(folder, GUIDE_NAME),
                            spares_path=os.path.join(folder, SPARE_PRICES_NAME),
                            binder_path=os.path.join(folder, BINDER_PRICES_NAME) if binder else None)


def prices_block(prices):
    """The page's prices as a JSON <script> block, safe inside HTML."""
    data = json.dumps(prices, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script id="{BLOCK_ID}" type="application/json">{data}</script>'


def refresh_html(path, prices):
    """Swap the prices in an overview page written by missing_cards.py for
    `prices`. False if there's no page, or it's too old to have a prices
    block."""
    try:
        with open(path, encoding="utf-8") as f:
            page = f.read()
    except FileNotFoundError:
        return False
    block = prices_block(prices)
    new, n = _BLOCK.subn(lambda _: block, page, count=1)
    if not n:
        return False
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new)
    os.replace(tmp, path)
    return True
