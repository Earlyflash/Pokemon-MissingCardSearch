#!/usr/bin/env python3
"""
Distribution page (distribution.html)
-------------------------------------
How the collection is spread over sets and rarities: a
table per language with a row for every set any card is owned from (however
few), newest first, a column per rarity and the total at the end. Japanese
and English rarities are matched up (rarity.RARITY_COLUMNS), so the tables
have the same columns: the Japanese AR is where the English IR is.

missing_cards.py works the numbers out from the RareCandy export, writes
them to distribution.csv (a row per set and rarity) and then writes this
page. Every copy counts, or each card once with "Count duplicates" off. To
rebuild the page by hand:

  python distribution_page.py

A cell with just one card in it shows the card when pointed at, and links to
it on PulseTCG. A rarity the set doesn't have gets a dash. Both come from
price_search.py, which reads each set from PulseAPI now and then into
distribution_sets.json (see read_pulse_sets), and TCGdex's rarities, which
missing_cards.py keeps in set_rarities.json.
"""
import argparse
import csv
import datetime
import difflib
import html
import json
import os
import re
import time
import unicodedata
import urllib.parse
from dataclasses import replace

from data_dir import DATA_DIR, ensure_parent, pages_path
from rarity import BADGE_CSS, RARITY_COLUMNS, matched_rarity, pulse_rarity_column, rarity_column
import site_nav

CSV_NAME = "distribution.csv"
CARDS_NAME = "distribution_cards.csv"    # every card counted
PULSE_NAME = "distribution_sets.json"    # read_pulse_sets' answers
SET_RARITIES_NAME = "set_rarities.json"  # missing_cards.set_rarities'
PAGE_NAME = "distribution.html"
CARDMARKET_SEARCH = "https://www.cardmarket.com/en/Pokemon/Products/Search?searchString={}"
PULSE_DAYS = 30      # how often a set is read from PulseAPI again...
PULSE_NEW_DAYS = 3   # ...or if it came out in the last PULSE_NEW_FOR days
PULSE_NEW_FOR = 60
COLUMNS = ["Set Name", "TCGdex Set", "Language", "Release Date", "Rarity", "Cards", "Copies"]


def read_distribution(path):
    """distribution.csv's rows, or [] if missing_cards.py hasn't written one."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_json(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=0, sort_keys=True)
    os.replace(tmp, path)


def set_due(entry, released, now):
    """Whether a set should be read from PulseAPI (again)."""
    if not entry:
        return True
    new = released >= f"{datetime.date.fromtimestamp(now - PULSE_NEW_FOR * 86400):%Y-%m-%d}"
    return now - entry.get("at", 0) > (PULSE_NEW_DAYS if new else PULSE_DAYS) * 86400


def _best_print(hits):
    """The plainest of a card's products on PulseAPI: not a stamped promo,
    a reverse holo or a 1st edition if there's another."""
    return min(hits, key=lambda h: (
        bool(h.get("promo_info")), "reverse" in (h.get("material") or "").lower(),
        "1st-edition" in (h.get("slug") or ""), (h.get("material") or "Holo") != "Holo"))


def _words(name):
    """A name's words, without accents, case or punctuation."""
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", plain.replace("'", ""))


def _same_set(ours, theirs):
    """Whether PulseAPI's name for a set is near enough ours: the plugin's
    guess from a card or two can be another set altogether."""
    a, b = " ".join(_words(ours)), " ".join(_words(theirs))
    return a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() >= 0.6


def pulse_set(by_number, cards, japanese, set_id=""):
    """What the page needs of a set on PulseAPI, from its products by card
    number (PulseAPI.set_cards): {"rarities": [code, ...], "cards": {number:
    [slug, picture]}} for the owned `cards`' numbers."""
    # English galleries (TG01, GG01, ...) are part of their main set there.
    prefix = cards[0].set_name.endswith("Gallery")
    by_number = {n: [h for h in hits if _same_set(cards[0].set_name, h.get("set_name"))]
                 for n, hits in by_number.items()}
    numbers = {n: hits for n, hits in by_number.items() if not prefix or not n[:1].isdigit()}
    rarities = set()
    for hits in numbers.values():
        for h in hits:
            promo_set = "promo" in (h.get("set_name") or "").lower()
            if h.get("promo_info") and not promo_set:
                continue
            name = (h.get("rarity") or "").strip()
            if name.strip("\u2014-"):
                rarities.add(pulse_rarity_column(name, japanese, set_id))
            elif promo_set:
                rarities.add("P")
    found = {}
    for c in cards:
        number = _norm(c.local_id)
        hits = [h for h in numbers.get(number, ())
                if _words(h.get("card_name"))[:1] == _words(c.name_en or c.name)[:1]]
        if hits:
            h = _best_print(hits)
            found[number] = [h.get("slug") or "", h.get("image_url") or ""]
    return {"rarities": sorted(rarities), "cards": found}


def _norm(number):
    from marketplaces.pulseapi import norm_number
    return norm_number(number)


def read_pulse_sets(pulse, ctx, groups, folder, now=None):
    """Read from PulseAPI the sets that are due it (see set_due) into
    PULSE_NAME: `groups` is price_search.load_missing's for CARDS_NAME. A
    set the search has already read costs nothing more. It's saved after
    each set, and one that fails is tried again next time. Returns (sets
    read, sets that failed)."""
    now = time.time() if now is None else now
    path = os.path.join(folder, PULSE_NAME)
    data = _read_json(path)
    released = {(r["Set Name"], r["Language"]): r["Release Date"]
                for r in read_distribution(os.path.join(folder, CSV_NAME))}
    read = failed = 0
    for s, cards in groups:
        key = f"{s['set_name']}|{s['language']}"
        entry = data.get(key)
        wanted = {_norm(c.local_id) for c in cards}
        if not (set_due(entry, released.get((s["set_name"], s["language"]), ""), now)
                or wanted - set(entry.get("asked", ()))):
            continue
        try:
            # PulseAPI has a gallery's cards under the main set's name.
            main = re.sub(r" (Galarian|Trainer) Gallery$", "", s["set_name"])
            pulse_id, first = pulse.find_set([replace(c, set_name=main) for c in cards], ctx)
            by_number = pulse.set_cards(pulse_id, s["language"], first, ctx) if pulse_id else {}
        except Exception as e:  # noqa: BLE001 -- the page does without, as for any search
            failed += 1
            ctx.log(f"{s['set_name']}: couldn't read the set for the distribution page: {e}")
            if "quota" in str(e) or "refused the key" in str(e):
                break
            continue
        data[key] = {"at": now, "asked": sorted(wanted),
                     **pulse_set(by_number, cards, s["language"].lower() == "japanese", s["set_id"])}
        _save_json(path, data)
        read += 1
    return read, failed


def possible_rarities(set_name, language, code, owned, pulse, tcgdex):
    """The matched rarities a set has cards of, or None if not known. Both
    sources leave some out, so it takes PulseAPI's too, or at least
    TCGdex's having every one of several rarities `owned`."""
    read = pulse.get(f"{set_name}|{language}", {}).get("rarities", ())
    japanese = language.lower() == "japanese"
    names = tcgdex.get("ja" if japanese else "en", {}).get(code, ())
    found = {rarity_column("", name, japanese, code) for name in names}
    found = {matched_rarity(c, language) for c in found | set(read)}
    return found if read or (len(owned) >= 4 and set(owned) <= found) else None


def single_cards(rows, pulse):
    """{(set name, language, matched rarity): card} for the cells with one
    card in them, from CARDS_NAME's `rows`: its name, number, picture, link
    and where that goes. Cardmarket's search stands in for a card PulseAPI
    doesn't have."""
    cells = {}
    for r in rows:
        key = (r["Set Name"], r["Language"], matched_rarity(r["Rarity"], r["Language"]))
        cells.setdefault(key, []).append(r)
    out = {}
    for key, cards in cells.items():
        if len(cards) != 1:
            continue
        [r] = cards
        name, number = r["English Name"] or r["Card Name"], r["Card Number"]
        slug, picture = pulse.get(f"{key[0]}|{key[1]}", {}).get("cards", {}).get(
            _norm(number), ("", ""))
        out[key] = {
            "name": name, "number": "" if number == name else number,
            "picture": picture or r["Picture"],
            "url": (f"https://pulsetcg.io/card/{urllib.parse.quote(slug)}" if slug
                    else CARDMARKET_SEARCH.format(urllib.parse.quote_plus(name))),
            "site": "PulseTCG" if slug else "Cardmarket"}
    return out


def rarity_columns(used):
    """[(key, Japanese code, English code, name, badge colour)] for the
    matched rarities in `used`, commonest first, and codes we
    don't know last."""
    known = {c[0] for c in RARITY_COLUMNS}
    return ([(c[0], *c[:4]) for c in RARITY_COLUMNS if c[0] in used]
            + [(code, code, code, code, "") for code in sorted(set(used) - known)])


def table(rows):
    """(columns, sets) for the tables. Each set is a dict with name,
    language, code, released and counts ({matched rarity: (copies, cards)}),
    newest first, sets with no known date last."""
    sets = {}
    for r in rows:
        s = sets.setdefault((r["Set Name"], r["Language"]), {
            "name": r["Set Name"], "language": r["Language"], "code": r["TCGdex Set"],
            "released": r["Release Date"], "counts": {}})
        key = matched_rarity(r["Rarity"], r["Language"])
        s["counts"][key] = _total([s["counts"].get(key, (0, 0)), (int(r["Copies"]), int(r["Cards"]))])
    ordered = sorted(sets.values(), key=lambda s: (s["name"].lower(), s["language"]))
    ordered.sort(key=lambda s: s["released"], reverse=True)
    return rarity_columns({c for s in ordered for c in s["counts"]}), ordered


def _total(counts):
    counts = list(counts)
    return sum(c[0] for c in counts), sum(c[1] for c in counts)


STYLE = """
:root {
  --bg: #f4f3ef; --panel: #ffffff; --text: #1c1c1e; --muted: #6e6e73; --line: #e4e2dc;
  --track: #d5d3cc; --accent: #1a7fd4; --good: #1f9d63;
  --shadow: 0 1px 2px rgba(20, 20, 30, .06), 0 4px 14px rgba(20, 20, 30, .06);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #111113; --panel: #1b1b1e; --text: #f2f2f4; --muted: #9d9da6; --line: #2c2c31;
    --track: #3a3a40; --accent: #5cb3ff; --good: #3fcf8e;
    --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 4px 14px rgba(0, 0, 0, .25);
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); -webkit-font-smoothing: antialiased;
       font: 15px/1.4 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", "Yu Gothic", sans-serif; }
main { max-width: 1180px; margin: 0 auto; padding: 36px 16px 64px; }
header.top .stat { background: var(--panel); }
header.top .stat b span { font-size: inherit; color: inherit; }
.controls { display: flex; flex-wrap: wrap; gap: 10px 22px; align-items: center; padding: 10px 14px;
            background: var(--panel); border-radius: 14px; box-shadow: var(--shadow); }
.controls select { font: inherit; padding: 6px 10px; border-radius: 8px; border: 1px solid var(--line);
                   background: var(--bg); color: var(--text); }
.switch { display: inline-flex; gap: 10px; align-items: center; cursor: pointer; user-select: none; }
.switch input { position: absolute; opacity: 0; pointer-events: none; }
.switch i { width: 38px; height: 22px; border-radius: 11px; background: var(--track); position: relative;
            transition: background .2s; flex: none; }
.switch i::after { content: ""; position: absolute; top: 3px; left: 3px; width: 16px; height: 16px;
                   border-radius: 50%; background: #fff; transition: transform .2s; }
.switch input:checked + i { background: var(--good); }
.switch input:checked + i::after { transform: translateX(16px); }
.switch input:focus-visible + i { outline: 2px solid var(--good); outline-offset: 2px; }
h2 { font-size: 22px; letter-spacing: -0.01em; margin: 28px 4px 10px; }
h2 small { color: var(--muted); font-size: 14px; font-weight: 400; letter-spacing: 0; margin-left: 6px; }
thead th { vertical-align: top; cursor: default; }
thead .rarity { cursor: inherit; margin-top: 2px; }
.wrap { background: var(--panel); border-radius: 16px; box-shadow: var(--shadow); }
table { border-collapse: separate; border-spacing: 0; width: 100%; font-variant-numeric: tabular-nums;
        table-layout: fixed; min-width: 1060px; }
th, td { padding: 7px 6px; text-align: right; border-bottom: 1px solid var(--line); white-space: nowrap; }
thead th { position: sticky; top: 0; z-index: 2; background: var(--panel); font-size: 12px; color: var(--muted); font-weight: 650; padding-top: 12px; padding-bottom: 10px; }
thead th.set { z-index: 3; border-top-left-radius: 16px; }
thead th.total { border-top-right-radius: 16px; }
th.set { text-align: left; position: sticky; left: 0; z-index: 1; background: var(--panel); padding-left: 16px;
         white-space: normal; width: 220px; }
tbody th.set { font-weight: 600; line-height: 1.25; }
th.set small { color: var(--muted); font-weight: 400; font-size: 12px; margin-left: 4px; }
.date { text-align: left; color: var(--muted); width: 108px; }
.total { font-weight: 700; padding-right: 16px; width: 70px; }
tbody tr:hover > * { background: color-mix(in srgb, var(--accent) 7%, var(--panel)); }
tfoot th, tfoot td { font-weight: 700; border-bottom: 0; }
td.none { color: color-mix(in srgb, var(--muted) 60%, transparent); cursor: default; }
a.one { color: inherit; text-decoration: underline dotted var(--accent) 2px; text-underline-offset: 4px;
        padding: 6px 4px; margin: -6px -4px; }
a.one:focus-visible { outline: 2px solid var(--accent); border-radius: 6px; }
#tip { position: fixed; z-index: 10; width: 208px; padding: 10px; border-radius: 14px; color: var(--text);
       background: var(--panel); border: 1px solid var(--line); text-decoration: none; line-height: 1.3;
       box-shadow: 0 4px 10px rgba(0, 0, 0, .15), 0 16px 40px rgba(0, 0, 0, .3); }
#tip[hidden] { display: none; }
#tip img { display: block; width: 100%; aspect-ratio: 63 / 88; object-fit: contain; border-radius: 8px;
           margin-bottom: 8px; }
#tip img[hidden] { display: none; }
#tip b { display: block; font-size: 14px; }
#tip small { color: var(--accent); font-size: 12px; }
/* Too narrow for the table: it scrolls in a box of its own, so its top row sticks to that. */
@media (max-width: 1091px) { .wrap { overflow: auto; max-height: calc(100vh - 24px); } }
.note { color: var(--muted); font-size: 13px; margin: 18px 4px 0; }
@media (max-width: 640px) {
  th.set { width: 130px; padding-left: 12px; font-size: 13px; }
  th.set small { display: block; margin: 0; }
}
"""

SCRIPT = """
const dups = document.getElementById('dups'), order = document.getElementById('order');
function count() {
  document.querySelectorAll('[data-copies]').forEach(el => {
    el.textContent = (+(dups.checked ? el.dataset.copies : el.dataset.cards)).toLocaleString('en-GB');
  });
}
function sort() {
  const way = order.value === 'old' ? 1 : -1;
  document.querySelectorAll('tbody').forEach(body => [...body.rows].sort((a, b) => {
    const x = a.dataset.date, y = b.dataset.date;
    if (!x || !y) return !x - !y;  // no date known: always last
    return x === y ? 0 : x < y ? -way : way;
  }).forEach(tr => body.appendChild(tr)));
}
dups.addEventListener('change', count);
order.addEventListener('change', sort);
// The card in a cell with just one: shown on pointing at it, tabbing to it or a first tap.
const tip = document.getElementById('tip'), pic = tip.querySelector('img');
let at = null, timer = 0, touch = false;
pic.addEventListener('error', () => { pic.hidden = true; });
function show(a) {
  clearTimeout(timer);
  if (at === a) return;
  at = a;
  const d = a.dataset;
  tip.href = a.href;
  pic.hidden = !d.pic;
  if (d.pic) pic.src = d.pic; else pic.removeAttribute('src');
  tip.querySelector('b').textContent = d.name + (d.no ? ' #' + d.no : '');
  tip.querySelector('small').textContent = 'See it on ' + d.site + ' →';
  tip.hidden = false;
  const r = a.getBoundingClientRect(), w = tip.offsetWidth, h = d.pic ? 340 : tip.offsetHeight;
  tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + 'px';
  // Below the number, or above it where there's no room; close enough to move onto.
  if (r.bottom + h + 8 <= innerHeight || r.top < innerHeight - r.bottom) {
    tip.style.top = Math.max(8, Math.min(r.bottom + 4, innerHeight - h - 8)) + 'px';
    tip.style.bottom = 'auto';
  } else {
    tip.style.top = 'auto';
    tip.style.bottom = innerHeight - r.top + 4 + 'px';
  }
}
function hide() { clearTimeout(timer); tip.hidden = true; at = null; }
function later() { clearTimeout(timer); timer = setTimeout(hide, 200); }
document.addEventListener('pointerdown', e => {
  touch = e.pointerType === 'touch';
  if (!e.target.closest('.one, #tip')) hide();
});
document.querySelectorAll('.one').forEach(a => {
  a.addEventListener('pointerenter', e => { if (e.pointerType !== 'touch') show(a); });
  a.addEventListener('pointerleave', e => { if (e.pointerType !== 'touch') later(); });
  a.addEventListener('focus', () => { if (!touch) show(a); });
  a.addEventListener('blur', later);
  a.addEventListener('click', e => { if (touch && at !== a) { e.preventDefault(); show(a); } });
});
tip.addEventListener('pointerenter', () => clearTimeout(timer));
tip.addEventListener('pointerleave', e => { if (e.pointerType !== 'touch') later(); });
addEventListener('scroll', hide, {passive: true, capture: true});
addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
// The browser may have kept the last choices over a reload.
count(); sort();
"""


def _number(counts):
    copies, cards = counts
    return f'<span data-copies="{copies}" data-cards="{cards}">{copies:,}</span>'


def _date(released):
    try:
        return f"{datetime.date.fromisoformat(released):%d %b %Y}"
    except ValueError:
        return released or "Unknown"


def _badge(code, colour):
    return f'<span class="rarity{f" r-{colour}" if colour else ""}">{html.escape(code)}</span>'


def _table(language, columns, sets, singles, possible):
    """One language's table. Every language gets the same columns, so they
    line up, headed with its own codes."""
    e = html.escape
    english = language.lower() == "english"
    head = "".join(f'<th scope="col" title="{e(name)}">{_badge(en if english else ja, colour)}</th>'
                   for _, ja, en, name, colour in columns)

    def cell(s, column):
        key, ja, en = column[:3]
        if key in s["counts"]:
            number = _number(s["counts"][key])
            c = singles.get((s["name"], language, key))
            if not c:
                return f"<td>{number}</td>"
            return (f'<td><a class="one" href="{e(c["url"])}" target="_blank" rel="noopener" '
                    f'data-name="{e(c["name"])}" data-no="{e(c["number"])}" '
                    f'data-pic="{e(c["picture"])}" data-site="{c["site"]}">{number}</a></td>')
        has = possible.get((s["name"], language))
        if has is None or key in has:
            return "<td></td>"
        return f'<td class="none" title="{e(s["name"])} has no {e(en if english else ja)} cards">-</td>'

    def cells(some):
        if len(some) == 1 and some is not sets:
            return "".join(cell(some[0], c) for c in columns) + total(some)
        return "".join(
            f"<td>{_number(_total(got)) if got else ''}</td>"
            for c in columns for got in [[s["counts"][c[0]] for s in some if c[0] in s["counts"]]]
        ) + total(some)

    def total(some):
        return f'<td class="total">{_number(_total(c for s in some for c in s["counts"].values()))}</td>'

    body = []
    for s in sets:
        code = f" <small>{e(s['code'])}</small>" if s["code"] else ""
        body.append(f'<tr data-date="{e(s["released"])}"><th scope="row" class="set">{e(s["name"])}'
                    f'{code}</th><td class="date">{e(_date(s["released"]))}</td>{cells([s])}</tr>')
    return (f'<section><h2>{e(language)} <small>{len(sets)} set(s)</small></h2>'
            f'<div class="wrap"><table><thead><tr><th scope="col" class="set">Set</th>'
            f'<th scope="col" class="date">Released</th>{head}'
            f'<th scope="col" class="total">Total</th></tr></thead><tbody>{"".join(body)}</tbody>'
            f'<tfoot><tr><th scope="row" class="set">All sets</th><td></td>{cells(sets)}</tr></tfoot>'
            f'</table></div></section>')


def _tables(columns, sets, singles, possible):
    """A table per language, the one with the most copies first."""
    groups = {}
    for s in sets:
        groups.setdefault(s["language"], []).append(s)
    return "".join(_table(language, columns, group, singles, possible) for language, group in sorted(
        groups.items(), key=lambda g: -_total(c for s in g[1] for c in s["counts"].values())[0]))


def write_distribution_html(rows, path, cards=(), pulse=None, tcgdex=None):
    """Write the page for distribution.csv's `rows`, with CARDS_NAME's rows
    and what PULSE_NAME and SET_RARITIES_NAME hold; returns the sets listed."""
    e = html.escape
    columns, sets = table(rows)
    singles = single_cards(cards, pulse or {})
    possible = {(s["name"], s["language"]): possible_rarities(
        s["name"], s["language"], s["code"], s["counts"], pulse or {}, tcgdex or {}) for s in sets}
    count = len(sets)
    total = _total(c for s in sets for c in s["counts"].values())
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{e(site_nav.page_title("Distribution"))}</title>'
        f'<style>{site_nav.HEADER_CSS}{STYLE}{BADGE_CSS}{site_nav.NAV_CSS}</style></head>'
        f'<body>{site_nav.nav_html(PAGE_NAME)}<main>'
        '<header class="top"><div class="intro"><h1>Distribution</h1>'
        '<p class="sub">Cards owned from each set, by rarity · updated '
        f'{datetime.datetime.now():%d %b %Y, %H:%M}</p></div><div class="stats">'
        f'<div class="stat"><b>{_number(total)}</b><span>cards</span></div>'
        f'<div class="stat"><b>{count}</b><span>sets</span></div></div></header>'
        '<div class="controls"><label class="switch"><input type="checkbox" id="dups" checked><i></i>'
        'Count duplicates</label><label>Order <select id="order">'
        '<option value="new">Newest first</option><option value="old">Oldest first</option>'
        '</select></label></div>'
        + (_tables(columns, sets, singles, possible) if sets else '<p class="note">No cards yet.</p>')
        + '<p class="note">Matching Japanese and English rarities are in the same place in each '
        'table, under the code the cards print: an English UR is a Japanese SR. Hover over a rarity for '
        'its full name. Cards with no rarity listed, such '
        'as the base cards of the Japanese 30th Celebration and MEGA Dream ex, are counted as '
        'Common. PR is 30th Celebration\'s Pikachu Rare. Sealed '
        'products aren\'t counted. A - means the set has no cards of that rarity; a blank, that '
        'none are owned or it isn\'t known. Point at (or tap) an underlined number to see the '
        'card.</p><a id="tip" target="_blank" rel="noopener" hidden><img alt=""><b></b>'
        '<small></small></a>'
        f'</main><script>{SCRIPT}</script></body></html>')
    ensure_parent(path)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(tmp, path)
    return count


def build(folder, csv_path=None, out=None):
    """Write the page from the files in `folder`; returns the sets listed,
    or None when there's no distribution.csv to build from."""
    csv_path = csv_path or os.path.join(folder, CSV_NAME)
    if not os.path.isfile(csv_path):
        return None
    return write_distribution_html(
        read_distribution(csv_path), out or pages_path(folder, PAGE_NAME),
        read_distribution(os.path.join(folder, CARDS_NAME)),
        _read_json(os.path.join(folder, PULSE_NAME)),
        _read_json(os.path.join(folder, SET_RARITIES_NAME)))


def main(argv=None):
    p = argparse.ArgumentParser(description="Write the distribution page from missing_cards.py's "
                                            "distribution.csv.")
    p.add_argument("--data", default=DATA_DIR,
                   help="Folder with missing_cards.py's files (default: %(default)s).")
    p.add_argument("--out", help="Page to write (default: distribution.html in pages/ there).")
    args = p.parse_args(argv)
    out = args.out or pages_path(args.data, PAGE_NAME)
    n = build(args.data, out=out)
    if n is None:
        raise SystemExit(f"No {CSV_NAME} in {args.data}: run missing_cards.py first.")
    print(f"Wrote {n} set(s) to {os.path.abspath(out)}")


if __name__ == "__main__":
    main()
