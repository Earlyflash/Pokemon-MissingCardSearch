#!/usr/bin/env python3
"""
Homepage (index.html)
---------------------
The front page publish.sh uploads with the other pages: a big tile for each
of them (Missing cards, Prices, Binders, Spares,
Distribution) with its headline numbers and a fan
of card pictures, read from the files the nightly run leaves in
~/PokemonData (or $POKEMON_DATA_DIR):

  * Missing cards: missing_cards.csv, priced at Pulse's market price from
    price_guide.csv; the pictures are the most valuable missing cards',
    taken from missing_cards.html.
  * Prices: offers.csv, the shop listings price_search.py found, and the
    most valuable of those cards' pictures.
  * Binders: the sets in binder.html and how many of their cards are owned;
    instead of cards, the fan is the newest three sets' binders, closed, as binder.html draws them.
  * Spares: spares.csv and spare_prices.csv, as spares.html counts them
    (bulk left out of the worth), and the most valuable spares' pictures.
  * Distribution: distribution.csv; a bar per rarity instead of pictures.

A page that isn't there is left off, and any number that can't be worked
out is just not shown.

  python homepage.py --out index.html missing_cards.html price_table.html binder.html spares.html distribution.html
"""
import argparse
import csv
import datetime
import html
import json
import os
import re
from decimal import Decimal, InvalidOperation

from binder_page import PAGE_NAME as BINDER_PAGE, PICTURE_SUFFIXES
from card_prices import GUIDE_NAME, OFFERS_NAME, SPARE_PRICES_NAME, read_spare_prices
from data_dir import DATA_DIR, ensure_parent, pages_path
from distribution_page import CSV_NAME as DISTRIBUTION_NAME, read_distribution, table
from rarity import BADGE_CSS
from spares_page import SPARES_NAME, read_spares, spare_rows

MISSING_NAME = "missing_cards.csv"
# Each page's tile: label, title, blurb, colour.
PAGES = {
    "missing_cards.html": ("Collection", "Missing cards", "Every set you collect, how close it "
                           "is to done and the cards still to find.", "#1f9d63"),
    "price_table.html": ("Shopping", "Prices", "What the missing cards cost: every shop listing "
                         "found overnight, with Cardmarket and Pulse to compare.", "#df7a22"),
    "binder.html": ("Collection", "Binders", "Each set as it sits in its binder: what's in the "
                    "pockets and what's still to fill.", "#7c5cff"),
    "spares.html": ("Trading", "Spares", "Cards you own more than once, priced to trade or sell.",
                    "#1a7fd4"),
    "distribution.html": ("Collection", "Distribution", "Every set with a card in the collection, "
                          "and how many of each rarity.", "#d0487e"),
}
# Missing cards the picture sites only have a card back for (M6a's red, green
# and blue Mews): still counted, but not in the tiles' pictures.
NO_PICTURE = {"M6a-R", "M6a-G", "M6a-B"}
_PIC = re.compile(r'<li class="card[^"]*" data-id="([^"]+)"><a class="pic" href="[^"]*"[^>]*>'
                  r'<img data-src="([^"]+)"')
_BINDERS = re.compile(r'<script type="application/json" id="binder-data">(.*?)</script>', re.S)


def _rows(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def _money(text):
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError):
        return None


def _pulse(folder):
    """{card id: Pulse price} from price_guide.csv:
    the lowest where a card has several, as the pages show."""
    out = {}
    for r in _rows(os.path.join(folder, GUIDE_NAME)):
        price = _money(r.get("Price (GBP)"))
        if r.get("Marketplace") == "pulseapi" and price:
            card = r["TCGdex Card ID"]
            out[card] = min(price, out.get(card, price))
    return out


def _pictures(folder):
    """{card id: picture URL} from the set overview."""
    try:
        with open(pages_path(folder, "missing_cards.html"), encoding="utf-8") as f:
            return {i: url for i, url in _PIC.findall(f.read()) if i not in NO_PICTURE}
    except FileNotFoundError:
        return {}


def _binder_sets(folder):
    """The sets in the binder page (missing_cards.binder_data's list), less
    the "with variants" binders, which hold the same cards again."""
    try:
        with open(pages_path(folder, BINDER_PAGE), encoding="utf-8") as f:
            found = _BINDERS.search(f.read())
    except FileNotFoundError:
        return []
    sets = json.loads(found.group(1))["sets"] if found else []
    return [s for s in sets if not s["key"].endswith("-variants")]


def _cover(s):
    """(picture URL or None, logo URL or None, name) for a set's closed
    binder, picked as binder.html's cover() does: the next-to-last numbered
    card with a picture, usually the set's special art rare."""
    pictured = [c for c in s["cards"] if c.get("i")]
    pictured = [c for c in pictured if re.fullmatch("[0-9]+", c["n"])] or pictured
    top = pictured[max(0, len(pictured) - 2)] if pictured else None
    art = top["i"] + PICTURE_SUFFIXES[top.get("k", 0)][0] if top else None
    return art, s.get("logo"), s["name"]


def _top(ids, value, pictures, n=3):
    """The pictures of the `n` most valuable of `ids` that have one."""
    ranked = sorted(set(ids), key=lambda i: value.get(i) or 0, reverse=True)
    return [pictures[i] for i in ranked if pictures.get(i)][:n]


def _bars(rows, n=7):
    """A small bar chart of the `n` most owned rarities."""
    columns, sets = table(rows)
    columns = [(c[0], c[3], c[4]) for c in columns]
    counts = {code: sum(s["counts"].get(code, (0, 0))[0] for s in sets) for code, _, _ in columns}
    top = sorted((c for c in columns if c[2]), key=lambda c: -counts[c[0]])[:n]
    most = max((counts[c[0]] for c in top), default=1)
    return "".join(
        f'<div><i class="rarity r-{colour}" style="height: {max(4, 150 * counts[code] // most)}px">'
        f'</i>{html.escape(code)}</div>' for code, _, colour in columns if (code, _, colour) in top)


def gather(folder):
    """{page: (big number, its label, smaller line, [picture URLs])} for
    the pages whose files are there. The binder page has _cover's tuples in
    place of picture URLs, and the distribution page _bars' HTML."""
    pulse, pictures = _pulse(folder), _pictures(folder)
    out = {}
    missing = _rows(os.path.join(folder, MISSING_NAME))
    if missing:
        ids = [r["TCGdex Card ID"] for r in missing]
        sets = {(r["Set Name"], r["Language"]) for r in missing}
        worth = sum(pulse.get(i, 0) for i in ids)
        line = f"in {len(sets)} set(s)" + (f" · about £{worth:,.0f} at Pulse prices" if worth else "")
        out["missing_cards.html"] = (len(missing), "cards missing", line, _top(ids, pulse, pictures))
    offers = _rows(os.path.join(folder, OFFERS_NAME))
    if offers:
        ids = {r["TCGdex Card ID"] for r in offers}
        shops = {r["Marketplace"] for r in offers}
        out["price_table.html"] = (len(ids), "missing cards in stock",
                                   f"{len(offers)} listing(s) from {len(shops)} shop(s)",
                                   _top(ids, pulse, pictures))
    binders = _binder_sets(folder)
    if binders:
        cards = [c for s in binders for c in s["cards"]]
        owned = [c for c in cards if c.get("o")]
        newest = sorted(binders, key=lambda s: s["released"] or "", reverse=True)[:3]
        covers = [_cover(s) for s in newest]
        covers[:2] = covers[:2][::-1]  # the newest in the middle, on top
        out[BINDER_PAGE] = (len(owned), "cards in binders",
                            f"of {len(cards):,} in {len(binders)} set(s)",
                            covers)
    spares = read_spares(os.path.join(folder, SPARES_NAME))
    if spares:
        rows = spare_rows(spares, read_spare_prices(os.path.join(folder, SPARE_PRICES_NAME))
                          .get("cards", {}))
        copies = sum(r["count"] for r in rows)
        worth = sum(r["value"] or 0 for r in rows if not r["bulk"])
        # Most valuable first; with no prices yet, cards past a set's main numbering first.
        rows.sort(key=lambda r: (-(r["value"] or 0), r["base"]))
        pics = [r["Picture"] for r in rows if r.get("Picture")][:3]
        out["spares.html"] = (copies, "spare copies",
                              f"of {len(rows)} card(s)" + (f" · worth £{worth:,.0f} without bulk"
                                                           if worth else ""), pics)
    rows = read_distribution(os.path.join(folder, DISTRIBUTION_NAME))
    if rows:
        sets = {(r["Set Name"], r["Language"]) for r in rows}
        out["distribution.html"] = (sum(int(r["Copies"]) for r in rows), "cards owned",
                                    f"from {len(sets)} set(s)", _bars(rows))
    return out


STYLE = """
:root {
  --bg: #f4f3ef; --panel: #ffffff; --text: #1c1c1e; --muted: #6e6e73; --line: #e4e2dc;
  --shadow: 0 1px 2px rgba(20, 20, 30, .06), 0 6px 20px rgba(20, 20, 30, .08);
  --lift: 0 4px 8px rgba(20, 20, 30, .08), 0 18px 40px rgba(20, 20, 30, .16);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #111113; --panel: #1b1b1e; --text: #f2f2f4; --muted: #9d9da6; --line: #2c2c31;
    --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 6px 20px rgba(0, 0, 0, .3);
    --lift: 0 4px 8px rgba(0, 0, 0, .5), 0 18px 40px rgba(0, 0, 0, .5);
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); -webkit-font-smoothing: antialiased;
       font: 16px/1.45 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", "Yu Gothic", sans-serif; }
main { max-width: 1080px; margin: 0 auto; padding: 56px 20px 72px; }
header { display: flex; align-items: center; gap: 18px; margin-bottom: 36px; }
.ball { width: 56px; height: 56px; flex: none; }
h1 { font-size: 40px; line-height: 1.05; letter-spacing: -0.03em; margin: 0; }
header p { margin: 4px 0 0; color: var(--muted); }
.tiles { display: grid; gap: 20px; }
a.tile { --c: #888; position: relative; display: grid; grid-template-columns: minmax(0, 1fr) 260px;
         align-items: center; gap: 24px; min-height: 230px; padding: 30px 34px; border-radius: 24px;
         color: inherit; text-decoration: none; overflow: hidden; background: var(--panel);
         border: 1px solid color-mix(in srgb, var(--c) 25%, var(--line)); box-shadow: var(--shadow);
         transition: transform .18s ease, box-shadow .18s ease; }
a.tile::before { content: ""; position: absolute; inset: 0; pointer-events: none;
                 background: radial-gradient(120% 140% at 100% 0%, color-mix(in srgb, var(--c) 26%, transparent),
                                             transparent 60%); }
a.tile:hover { transform: translateY(-3px); box-shadow: var(--lift); }
a.tile:focus-visible { outline: 3px solid var(--c); outline-offset: 3px; }
.text { position: relative; }
.label { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 700;
         text-transform: uppercase; letter-spacing: .08em; color: var(--c); }
.label::before { content: ""; width: 10px; height: 10px; border-radius: 50%; background: var(--c); }
h2 { font-size: 30px; letter-spacing: -0.02em; margin: 6px 0 4px; display: flex; align-items: center; gap: 10px; }
h2::after { content: "→"; font-size: 24px; color: var(--c); transition: transform .18s ease; }
a.tile:hover h2::after { transform: translateX(5px); }
.blurb { color: var(--muted); margin: 0 0 18px; max-width: 46ch; }
.big { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.big b { font-size: 46px; line-height: 1; letter-spacing: -0.03em; font-variant-numeric: tabular-nums; }
.big span { font-weight: 600; }
.line { color: var(--muted); font-size: 14px; margin-top: 4px; font-variant-numeric: tabular-nums; }
.fan { position: relative; height: 200px; }
.fan > * { position: absolute; top: 8px; left: 50%; width: 128px; aspect-ratio: 63 / 88; object-fit: cover;
           border-radius: 8px; box-shadow: 0 6px 18px rgba(0, 0, 0, .28); background: var(--line);
           transform-origin: 50% 110%; transition: transform .25s ease; }
.fan > :nth-child(1) { transform: translateX(-50%) rotate(-14deg) translateX(-42px); }
.fan > :nth-child(2) { transform: translateX(-50%) rotate(0deg); z-index: 2; }
.fan > :nth-child(3) { transform: translateX(-50%) rotate(14deg) translateX(42px); }
a.tile:hover .fan > :nth-child(1) { transform: translateX(-50%) rotate(-19deg) translateX(-56px); }
a.tile:hover .fan > :nth-child(2) { transform: translateX(-50%) translateY(-6px); }
a.tile:hover .fan > :nth-child(3) { transform: translateX(-50%) rotate(19deg) translateX(56px); }
.fan img.broken { visibility: hidden; }
/* A closed binder, as binder.html draws one: spine, the set's card and its logo. */
.fan .cover { border-radius: 3px 9px 9px 3px; overflow: hidden; background: #2d3038; color: #fff;
              padding: 9px 8px 0 13px; text-align: center; font-size: 13px; font-weight: 700; line-height: 1.2; }
.cover .art { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.cover::before { content: ""; position: absolute; inset: 0; z-index: 1;
                 background: linear-gradient(180deg, rgba(10, 10, 14, .6), rgba(10, 10, 14, 0) 45%); }
.cover::after { content: ""; position: absolute; inset: 0 auto 0 0; width: 9px; z-index: 2;
                background: linear-gradient(90deg, #1f2127, #4a4e59 60%, #1f2127); }
.cover .name { position: relative; z-index: 3; text-shadow: 0 1px 4px rgba(0, 0, 0, .7); }
.cover .logo { display: block; width: 100%; max-height: 46px; object-fit: contain;
               filter: drop-shadow(0 2px 4px rgba(0, 0, 0, .6)); }
.bars { position: relative; height: 200px; display: flex; align-items: flex-end; gap: 8px; }
.bars div { flex: 1; text-align: center; font-size: 12px; font-weight: 700; color: var(--muted); }
.bars .rarity { display: block; padding: 0; margin-bottom: 6px; border-radius: 6px 6px 2px 2px; cursor: inherit; }
footer { margin-top: 30px; color: var(--muted); font-size: 13px; text-align: center; }
@media (max-width: 720px) {
  main { padding-top: 32px; }
  h1 { font-size: 30px; }
  a.tile { grid-template-columns: 1fr; padding: 24px; min-height: 0; }
  .fan { height: 170px; order: -1; }
  .fan > * { width: 108px; }
  .big b { font-size: 38px; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
"""

TITLE = "Paul's Pokémon Cards"

# A Poké Ball, drawn rather than an image, so it needs nothing else.
BALL = ('<svg class="ball" viewBox="0 0 100 100" aria-hidden="true">'
        '<circle cx="50" cy="50" r="46" fill="#fff" stroke="#1c1c1e" stroke-width="6"/>'
        '<path d="M4 50a46 46 0 0 1 92 0z" fill="#e3350d" stroke="#1c1c1e" stroke-width="6"/>'
        '<circle cx="50" cy="50" r="14" fill="#fff" stroke="#1c1c1e" stroke-width="6"/>'
        '<circle cx="50" cy="50" r="6" fill="#fff" stroke="#1c1c1e" stroke-width="3"/></svg>')


def _cover_html(art, logo, name):
    """A closed binder for the fan; the set's name stands in for a logo
    that isn't there or doesn't load."""
    e = html.escape
    picture = f'<img class="art" src="{e(art)}" alt="" onerror="this.remove()">' if art else ""
    title = (f'<img class="logo" src="{e(logo)}" alt="{e(name)}" onerror="this.replaceWith(this.alt)">'
             if logo else e(name))
    return f'<div class="cover">{picture}<div class="name">{title}</div></div>'


def write_homepage(pages, path, folder=DATA_DIR):
    """Write the homepage linking `pages` (file names, in order), with each
    one's numbers from the files in `folder`."""
    e = html.escape
    stats = gather(folder)
    tiles = []
    for page in pages:
        kind, title, blurb, colour = PAGES.get(page, ("", page, "", "#888"))
        big, label, line, pics = stats.get(page, (None, "", "", []))
        numbers = (f'<div class="big"><b>{big:,}</b><span>{e(label)}</span></div>'
                   f'<div class="line">{e(line)}</div>' if big is not None else "")
        bars = isinstance(pics, str)
        fan = pics if bars else "".join(_cover_html(*p) if isinstance(p, tuple) else
                      f'<img src="{e(p)}" alt="" '
                      "onerror=\"this.className='broken'\">" for p in pics)
        tiles.append(
            f'<a class="tile" href="{e(page)}" style="--c: {colour}">'
            f'<div class="text"><span class="label">{e(kind)}</span><h2>{e(title)}</h2>'
            f'<p class="blurb">{e(blurb)}</p>{numbers}</div>'
            f'<div class="{"bars" if bars else "fan"}"{" aria-hidden=true" if bars else ""}>{fan}</div></a>')
    now = datetime.datetime.now()
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{e(TITLE)}</title><style>{BADGE_CSS}{STYLE}</style></head><body><main>'
        f'<header>{BALL}<div><h1>{e(TITLE)}</h1>'
        f'<p>Updated {now:%A %d %B, %H:%M}</p></div></header>'
        f'<div class="tiles">{"".join(tiles)}</div>'
        '<footer>Prices and stock are checked every night.</footer>'
        '</main></body></html>')
    ensure_parent(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


def main(argv=None):
    p = argparse.ArgumentParser(description="Write the homepage linking the published pages.")
    p.add_argument("pages", nargs="+", help="The pages to link, in order (e.g. missing_cards.html).")
    p.add_argument("--out", required=True, help="Where to write it (index.html).")
    p.add_argument("--data", default=DATA_DIR, help="Folder with the CSVs (default: %(default)s).")
    args = p.parse_args(argv)
    write_homepage(args.pages, args.out, args.data)


if __name__ == "__main__":
    main()
