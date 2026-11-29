#!/usr/bin/env python3
"""
Spares page (spares.html)
-------------------------
Every card you own more than once, from missing_cards.py's spares.csv, with
roughly what it's worth: PulseAPI's UK market price for each copy (from
price_search.py's spare_prices.csv) and that times the copies spare. It's
for trading: search by name (English or Japanese), number or set, pick a
set, sort by what it's worth, hide the bulk, and copy what's on screen as
plain text to paste into a message.

"Bulk" is a card in a set's base (numbered within its printed count, so not
one numbered past it, like ARs and SARs) worth `min_price` or less each, or with no price: the cards
the overview's Spares section leaves out. Here they're listed but can be
hidden.

missing_cards.py writes the page next to spares.csv, and price_search.py
rewrites it once it has priced the spares, so the overnight run keeps it up
to date. To rebuild it by hand:

  python spares_page.py
  python spares_page.py --spares spares.csv --prices spare_prices.csv --out spares.html
"""
import argparse
import csv
import datetime
import html
import os
from decimal import Decimal, InvalidOperation

from card_prices import SPARE_PRICES_NAME, read_spare_prices
from data_dir import data_path, ensure_parent
from marketplaces.base import FINISH_NORMAL, finish_key
from rarity import BADGE_CSS, rarity_badge

SPARES_NAME = "spares.csv"
PAGE_NAME = "spares.html"
# The language buttons' labels.
LANGUAGE_CODES = {"english": "EN", "japanese": "JP", "chinese": "CN", "korean": "KR"}
SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$", "JPY": "¥"}


def read_spares(path):
    """spares.csv's rows as dicts, or [] if missing_cards.py hasn't written one."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def _decimal(text):
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError):
        return None


def _number_key(number):
    """Card numbers in set order: 001 < 002 < 010 < 101 < TG01."""
    digits = "".join(ch for ch in number if ch.isdigit())
    return (not number.isdigit(), int(digits) if digits else 0, number)


def spare_rows(spares, prices, min_price=1):
    """One dict per spare card for the page: its spares.csv fields plus
    "count", "each" (Decimal or None), "url", "hover", "old" (PulseAPI sent
    no price this time, so it's the last one it did), "value" (each times
    count, or None), "base" and "bulk". Only plain prints are priced, as
    PulseAPI's price is the standard print's (see price_search.py)."""
    rows = []
    for r in spares:
        try:
            count = int(r.get("Spares") or 0)
        except ValueError:
            continue
        if count <= 0:
            continue
        plain = finish_key(r.get("Finish")) in (None, FINISH_NORMAL)
        price = prices.get(r["TCGdex Card ID"]) if plain else None
        each = _decimal(price[0]) if price else None
        base = (r.get("Base Set") or "").strip().lower() == "yes"
        rows.append({
            **r, "count": count, "each": each,
            "url": price[1] if price else "", "hover": price[2] if price else "",
            "old": bool(price and "last seen" in price[2]),
            "value": each * count if each is not None else None,
            "base": base, "bulk": base and (each is None or each <= Decimal(str(min_price))),
        })
    return rows


STYLE = """
:root {
  --bg: #f4f3ef; --panel: #ffffff; --text: #1c1c1e; --muted: #6e6e73; --line: #e4e2dc;
  --track: #ebe9e3; --accent: #1a7fd4; --good: #1f9d63;
  --shadow: 0 1px 2px rgba(20, 20, 30, .06), 0 4px 14px rgba(20, 20, 30, .06);
  --lift: 0 2px 4px rgba(20, 20, 30, .08), 0 12px 28px rgba(20, 20, 30, .12);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #111113; --panel: #1b1b1e; --text: #f2f2f4; --muted: #9d9da6; --line: #2c2c31;
    --track: #2a2a2f; --accent: #5cb3ff; --good: #3fcf8e;
    --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 4px 14px rgba(0, 0, 0, .25);
    --lift: 0 2px 4px rgba(0, 0, 0, .5), 0 14px 30px rgba(0, 0, 0, .45);
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); -webkit-font-smoothing: antialiased;
       font: 15px/1.45 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", "Yu Gothic", sans-serif; }
main { max-width: 1180px; margin: 0 auto; padding: 36px 16px 64px; }
header.top { display: flex; flex-wrap: wrap; gap: 24px; align-items: center; margin-bottom: 24px; }
header.top .intro { flex: 1 1 300px; }
h1 { font-size: 32px; letter-spacing: -0.02em; margin: 0 0 4px; }
.sub { color: var(--muted); margin: 0; }
.sub a { color: var(--accent); }
.stats { display: flex; flex-wrap: wrap; gap: 10px; }
.stat { background: var(--panel); border-radius: 14px; padding: 12px 16px; box-shadow: var(--shadow);
        min-width: 120px; }
.stat b { display: block; font-size: 24px; letter-spacing: -0.01em; font-variant-numeric: tabular-nums; }
.stat span { color: var(--muted); font-size: 13px; }
.controls { position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap; gap: 10px 18px;
            align-items: center; padding: 10px 14px; background: var(--panel); border-radius: 14px;
            box-shadow: var(--shadow); }
.controls input[type=search], .controls select {
  font: inherit; padding: 6px 10px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--bg); color: var(--text); }
.controls input[type=search] { flex: 1 1 220px; min-width: 0; }
.controls select { max-width: 100%; }
#set { max-width: 260px; }
.switch { display: inline-flex; gap: 10px; align-items: center; cursor: pointer; user-select: none; }
.switch input { position: absolute; opacity: 0; pointer-events: none; }
.switch i { width: 38px; height: 22px; border-radius: 11px; background: var(--track); position: relative;
            transition: background .2s; flex: none; }
.switch i::after { content: ""; position: absolute; top: 3px; left: 3px; width: 16px; height: 16px;
                   border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, .3);
                   transition: transform .2s; }
.switch input:checked + i { background: var(--good); }
.switch input:checked + i::after { transform: translateX(16px); }
.switch input:focus-visible + i { outline: 2px solid var(--good); outline-offset: 2px; }
button.copy { font: inherit; font-weight: 600; padding: 6px 14px; border-radius: 999px; border: 0;
              background: var(--accent); color: #fff; cursor: pointer; }
button.copy:hover { filter: brightness(1.08); }
.showing { color: var(--muted); margin: 14px 4px 8px; font-variant-numeric: tabular-nums; }
.showing b { color: var(--text); }
.wrap { background: var(--panel); border-radius: 16px; box-shadow: var(--shadow); overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { padding: 8px 12px; text-align: left; vertical-align: middle; border-bottom: 1px solid var(--line); }
thead th { font-size: 12px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted);
           font-weight: 650; white-space: nowrap; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover td { background: color-mix(in srgb, var(--accent) 5%, transparent); }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
td.pic { width: 52px; padding-right: 0; }
td.pic a { display: block; width: 40px; aspect-ratio: 63 / 88; border-radius: 4px; overflow: hidden;
           background: var(--track); }
td.pic img { width: 100%; height: 100%; object-fit: cover; display: block; }
td.pic img.broken { display: none; }
body:not(.pics) .pic { display: none; }
.cname { font-weight: 600; }
.alt, .set small, .where { display: block; color: var(--muted); font-size: 13px; }
.where { display: none; }
.tag { display: inline-block; margin-left: 6px; padding: 0 7px; border-radius: 999px; font-size: 11px;
       font-weight: 700; vertical-align: 1px; white-space: nowrap; }
.tag.bulk { color: var(--muted); background: var(--track); }
td .rarity { margin-left: 6px; vertical-align: 1px; }
.qty { font-weight: 700; }
td.each a { color: var(--text); text-decoration: none; }
td.each a:hover { text-decoration: underline; }
td.each a.old { color: var(--muted); }
td.each a.old::after { content: "*"; }
td.value { font-weight: 700; }
.none, td.paid { color: var(--muted); }
tr.bulk td { opacity: .7; }
body.hide-bulk tr.bulk { display: none; }
.empty { padding: 28px; text-align: center; color: var(--muted); }
h2 { font-size: 22px; letter-spacing: -0.01em; margin: 28px 0 2px; }
.h2sub { color: var(--muted); margin: 0 0 14px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(232px, 1fr)); gap: 12px; }
.tile { font: inherit; color: inherit; text-align: left; width: 100%; cursor: pointer;
        display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 14px; align-items: center;
        padding: 14px; border-radius: 16px;
        border: 1px solid color-mix(in srgb, var(--accent) 22%, var(--line));
        background: linear-gradient(150deg, color-mix(in srgb, var(--accent) 13%, var(--panel)), var(--panel) 65%);
        box-shadow: var(--shadow); transition: transform .15s ease, box-shadow .15s ease; }
.tile:hover { transform: translateY(-2px); box-shadow: var(--lift); }
.tile:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.tile[hidden] { display: none; }
.tile[aria-expanded="true"] { border-color: var(--accent);
        box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 30%, transparent), var(--lift); }
.count { grid-row: span 3; width: 76px; height: 76px; border-radius: 50%; display: flex;
         flex-direction: column; align-items: center; justify-content: center;
         background: color-mix(in srgb, var(--accent) 13%, transparent); }
.count b { font-size: 22px; line-height: 1.1; letter-spacing: -0.03em; font-variant-numeric: tabular-nums; }
.count small { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
.tname { font-weight: 650; line-height: 1.25; overflow-wrap: anywhere; align-self: end; }
.meta { color: var(--muted); font-size: 13px; font-variant-numeric: tabular-nums; }
.chip { justify-self: start; align-self: start; font-size: 12px; font-weight: 600; padding: 2px 9px;
        border-radius: 999px; color: var(--accent);
        background: color-mix(in srgb, var(--accent) 14%, transparent); }
.panel { margin-top: 16px; background: var(--panel); border-radius: 18px; box-shadow: var(--lift);
         border-top: 4px solid var(--accent); overflow: hidden; }
.panel[hidden] { display: none; }
.phead { display: flex; align-items: center; gap: 14px; padding: 16px 18px; border-bottom: 1px solid var(--line); }
.phead div { flex: 1; min-width: 0; }
.phead h3 { margin: 0; font-size: 19px; letter-spacing: -0.01em; }
.phead p { margin: 0; color: var(--muted); font-size: 14px; }
.close { font: inherit; font-size: 22px; line-height: 1; width: 36px; height: 36px; border-radius: 50%;
         border: 0; background: transparent; color: var(--muted); cursor: pointer; flex: none; }
.close:hover { background: var(--track); color: var(--text); }
.cards { list-style: none; margin: 0; padding: 14px 18px 18px; display: grid; gap: 18px 16px;
         grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }
.card { position: relative; display: flex; flex-direction: column; gap: 1px; font-size: 13px; min-width: 0; }
.card a.pic { position: relative; display: block; width: 100%; aspect-ratio: 63 / 88; border-radius: 8px;
              margin-bottom: 6px; background: var(--track); overflow: hidden; box-shadow: var(--shadow);
              transition: transform .15s ease, box-shadow .15s ease; }
.card a.pic:hover { transform: translateY(-3px) scale(1.02); box-shadow: var(--lift); }
.card img { width: 100%; height: 100%; object-fit: cover; display: block; }
.card img.broken { display: none; }
.card .rarity { position: absolute; left: 6px; bottom: 6px;
                box-shadow: 0 0 0 1.5px rgba(255, 255, 255, .85), 0 1px 4px rgba(0, 0, 0, .4); }
.card .copies { position: absolute; top: 8px; left: 8px; font-size: 13px; font-weight: 700; padding: 2px 9px;
                border-radius: 999px; cursor: help; color: var(--bg); background: var(--accent);
                box-shadow: 0 0 0 2px #fff, 0 2px 8px rgba(0, 0, 0, .45); }
.card .no { color: var(--muted); font-variant-numeric: tabular-nums; }
.card .cname { font-weight: 600; }
.card .alt { font-size: 13px; }
.card .px { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 4px; margin-top: 5px;
            padding-top: 5px; border-top: 1px solid var(--line); font-variant-numeric: tabular-nums; }
.card .px > * { display: flex; flex-direction: column; min-width: 0; line-height: 1.25;
                color: inherit; text-decoration: none; }
.card .px a:hover b { text-decoration: underline; }
.card .px i { font-style: normal; font-size: 10px; text-transform: uppercase; letter-spacing: .05em;
              color: var(--muted); }
.card .px b { font-size: 12.5px; font-weight: 600; }
.card .px .old b { color: var(--muted); font-weight: 500; }
.card .px .old b::after { content: "*"; }
.hint { color: var(--muted); font-size: 13px; margin: 12px 4px 0; }
#bysets { margin-top: 18px; }
.langs { display: inline-flex; gap: 4px; flex: none; }
.langs button { font: inherit; font-size: 12px; font-weight: 700; letter-spacing: .04em; padding: 4px 9px;
                border-radius: 7px; border: 1px solid var(--line); background: var(--bg); color: var(--muted);
                cursor: pointer; }
.langs button:hover { color: var(--text); }
.langs button[aria-pressed="true"] { background: var(--accent); border-color: var(--accent); color: #fff; }
.langs button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.seg { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--track); flex: none; }
.seg label { cursor: pointer; }
.seg input { position: absolute; opacity: 0; pointer-events: none; }
.seg span { display: block; padding: 5px 14px; border-radius: 8px; font-weight: 600; font-size: 14px;
            color: var(--muted); transition: background .15s, color .15s; }
.seg input:checked + span { background: var(--panel); color: var(--text); box-shadow: var(--shadow); }
.seg input:focus-visible + span { outline: 2px solid var(--accent); outline-offset: 1px; }
body:not(.view-sets) #bysets, body.view-sets #listing { display: none; }
body:not(.view-list) .thumbs { display: none; }
/* Pictures view: the list's rows as a grid of cards. */
body.view-gallery .wrap { background: none; box-shadow: none; overflow: visible; }
body.view-gallery thead { display: none; }
body.view-gallery table, body.view-gallery tbody { display: block; }
body.view-gallery tbody { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
                          gap: 18px 16px; }
body.view-gallery tbody tr { position: relative; display: grid; grid-template-columns: 1fr 1fr;
                             align-content: start; gap: 0 8px; min-width: 0; font-size: 13px; }
body.view-gallery td.pic, body.view-gallery td:nth-child(2) { grid-column: 1 / -1; }
body.view-gallery tbody tr[hidden] { display: none; }
body.view-gallery tbody tr:hover td:not(.qty) { background: none; }
body.view-gallery td { display: block; padding: 0; border: 0; text-align: left; }
body.view-gallery td.set, body.view-gallery td.paid, body.view-gallery .where { display: none; }
body.view-gallery td.pic { width: auto; display: block !important; }
body.view-gallery td.pic a { width: 100%; border-radius: 8px; margin-bottom: 6px; box-shadow: var(--shadow); }
body.view-gallery td.qty { position: absolute; top: 8px; left: 8px; font-size: 13px; padding: 2px 9px;
                           border-radius: 999px; color: var(--bg); background: var(--accent);
                           box-shadow: 0 0 0 2px #fff, 0 2px 8px rgba(0, 0, 0, .45); }
body.view-gallery td.each, body.view-gallery td.value { margin-top: 5px; padding-top: 5px;
                                                         border-top: 1px solid var(--line); }
body.view-gallery td.each::before, body.view-gallery td.value::before {
  display: block; color: var(--muted); font-size: 10px; font-weight: 400; text-transform: uppercase;
  letter-spacing: .05em; }
body.view-gallery td.each::before { content: "Each"; }
body.view-gallery td.value::before { content: "Total"; }
body.view-gallery .tag { margin-left: 0; margin-right: 4px; }
body.view-gallery td .rarity { margin-left: 0; margin-right: 4px; }
.note { color: var(--muted); font-size: 13px; margin: 14px 4px 0; }
@media (max-width: 700px) {
  h1 { font-size: 26px; }
  #set { max-width: none; flex: 1 1 100%; width: 100%; min-width: 0; }
  .paid, .set { display: none; }
  .where { display: block; }
  th, td { padding: 8px 6px; }
  td.pic a { width: 34px; }
  .grid { grid-template-columns: 1fr 1fr; gap: 10px; }
  .tile { grid-template-columns: 1fr; padding: 12px; }
  .count { grid-row: auto; width: 64px; height: 64px; }
  .cards { grid-template-columns: repeat(2, 1fr); }
}
"""

SCRIPT = """
const rows = [...document.querySelectorAll('tbody tr')];
const body = document.querySelector('tbody');
const q = document.getElementById('q'), set = document.getElementById('set');
const langs = [...document.querySelectorAll('.langs button')];
let lang = '';  // the language picked, '' for all
const sort = document.getElementById('sort');
const bulk = document.getElementById('bulk'), pics = document.getElementById('pics');
const cur = document.body.dataset.cur;
const money = v => cur + v.toLocaleString('en-GB', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const num = (tr, key) => tr.dataset[key] === '' ? -1 : parseFloat(tr.dataset[key]);
const visible = () => rows.filter(tr => !tr.hidden && !(bulk.checked && tr.classList.contains('bulk')));
function update() {
  const words = q.value.toLowerCase().split(/\\s+/).filter(Boolean);
  rows.forEach(tr => {
    tr.hidden = (set.value && tr.dataset.set !== set.value)
      || (lang && tr.dataset.lang !== lang)
      || !words.every(w => tr.dataset.search.includes(w));
  });
  // By set: only the language picked.
  document.querySelectorAll('.tile').forEach(t => { t.hidden = !!lang && t.dataset.lang !== lang; });
  const shown = visible();
  let copies = 0, worth = 0;
  shown.forEach(tr => { copies += +tr.dataset.count; worth += Math.max(num(tr, 'value'), 0); });
  document.getElementById('showing').innerHTML = shown.length
    ? `Showing <b>${shown.length}</b> card(s), <b>${copies}</b> cop${copies === 1 ? 'y' : 'ies'}, worth <b>${money(worth)}</b>`
    : 'No spares match.';
}
function order() {
  const by = sort.value;
  const natural = (a, b) => a.localeCompare(b, undefined, {numeric: true, sensitivity: 'base'});
  // The set tiles, and the pictures in each, follow the same Sort.
  const byItem = (a, b) => by === 'each' ? num(b, 'each') - num(a, 'each')
      : by === 'set' ? natural(a.dataset.no, b.dataset.no)
      : by === 'name' ? natural(a.dataset.name, b.dataset.name)
      : by === 'count' ? b.dataset.count - a.dataset.count || num(b, 'value') - num(a, 'value')
      : num(b, 'value') - num(a, 'value');
  document.querySelectorAll('.cards').forEach(list => [...list.children].sort(byItem)
    .forEach(li => list.append(li)));
  const tiles = document.querySelector('.grid');
  if (tiles) [...tiles.children].sort((a, b) => by === 'set' || by === 'name'
      ? natural(a.dataset.set, b.dataset.set)
      : by === 'count' ? b.dataset.count - a.dataset.count || num(b, 'value') - num(a, 'value')
      : by === 'each' ? num(b, 'each') - num(a, 'each')
      : num(b, 'value') - num(a, 'value'))
    .forEach(t => tiles.append(t));
  rows.sort((a, b) => by === 'each' ? num(b, 'each') - num(a, 'each')
      : by === 'set' ? natural(a.dataset.set, b.dataset.set) || natural(a.dataset.no, b.dataset.no)
      : by === 'name' ? natural(a.dataset.name, b.dataset.name)
      : by === 'count' ? b.dataset.count - a.dataset.count || num(b, 'value') - num(a, 'value')
      : num(b, 'value') - num(a, 'value'))
    .forEach(tr => body.append(tr));
}
function remember(key, box, cls) {
  try {
    const saved = localStorage.getItem('spares-' + key);
    if (saved !== null) box.checked = saved === '1';
  } catch (e) {}
  const apply = () => {
    document.body.classList.toggle(cls, box.checked);
    if (key === 'pics' && box.checked)
      document.querySelectorAll('img[data-src]').forEach(img => { img.src = img.dataset.src; img.removeAttribute('data-src'); });
    try { localStorage.setItem('spares-' + key, box.checked ? '1' : '0'); } catch (e) {}
    update();
  };
  box.addEventListener('change', apply);
  apply();
}
// Set tiles: one set's pictures open at a time, loaded when it's opened.
function closePanels() {
  document.querySelectorAll('.panel').forEach(p => p.hidden = true);
  document.querySelectorAll('.tile').forEach(t => t.setAttribute('aria-expanded', 'false'));
}
document.querySelectorAll('.tile').forEach(tile => tile.addEventListener('click', () => {
  const panel = document.getElementById(tile.dataset.panel), open = !panel.hidden;
  closePanels();
  if (open) return;
  panel.hidden = false;
  tile.setAttribute('aria-expanded', 'true');
  panel.querySelectorAll('img[data-lazy]').forEach(img => { img.src = img.dataset.lazy; img.removeAttribute('data-lazy'); });
  if (panel.getBoundingClientRect().top > innerHeight - 160)
    panel.scrollIntoView({behavior: 'smooth', block: 'start'});
}));
document.querySelectorAll('.close').forEach(b => b.addEventListener('click', closePanels));
q.addEventListener('input', update);
set.addEventListener('change', update);
function pickLang(value) {
  lang = value;
  langs.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lang === lang)));
  // Keep the set menu to that language's sets.
  [...set.options].forEach(o => { o.hidden = !!(o.value && lang && !o.value.endsWith(`(${lang})`)); });
  if (set.selectedOptions[0].hidden) set.value = '';
  try { localStorage.setItem('spares-lang', lang); } catch (e) {}
  update();
}
// Pressing the language that's on turns it off again: every language.
langs.forEach(b => b.addEventListener('click', () => pickLang(lang === b.dataset.lang ? '' : b.dataset.lang)));
try {
  const saved = localStorage.getItem('spares-lang');
  if (saved && langs.some(b => b.dataset.lang === saved)) pickLang(saved);
} catch (e) {}
sort.addEventListener('change', order);
remember('bulk', bulk, 'hide-bulk');
remember('pics', pics, 'pics');
// View: the list, the same rows as pictures, or the set tiles.
const views = [...document.querySelectorAll('input[name="view"]')];
function showView() {
  const v = views.find(r => r.checked).value;
  ['list', 'gallery', 'sets'].forEach(k => document.body.classList.toggle('view-' + k, v === k));
  if (v === 'gallery')
    document.querySelectorAll('tbody img[data-src]').forEach(img => { img.src = img.dataset.src; img.removeAttribute('data-src'); });
  try { localStorage.setItem('spares-view', v); } catch (e) {}
}
try {
  const saved = views.find(r => r.value === localStorage.getItem('spares-view'));
  if (saved) saved.checked = true;
} catch (e) {}
views.forEach(r => r.addEventListener('change', showView));
showView();
document.getElementById('copy').addEventListener('click', async e => {
  const text = visible().map(tr => tr.dataset.line).join('\\n');
  const btn = e.currentTarget, label = btn.textContent;
  try { await navigator.clipboard.writeText(text); btn.textContent = 'Copied'; }
  catch (err) { btn.textContent = 'Couldn\\'t copy'; }
  setTimeout(() => { btn.textContent = label; }, 1500);
});
"""


def _by_set(rows, money):
    """The "By set" view: a tile per set with spares that aren't bulk, most
    valuable first, each opening a panel of that set's pictures with their
    Pulse prices, most valuable first. The page's Sort menu reorders both."""
    e = html.escape
    sets = {}
    for r in rows:
        if not r["bulk"]:
            sets.setdefault((r["Set Name"], r["Language"]), []).append(r)
    if not sets:
        return ""
    worth = lambda cards: sum(r["value"] or 0 for r in cards)  # noqa: E731
    order = sorted(sets.items(), key=lambda kv: (-worth(kv[1]), kv[0][0].lower()))
    tiles, panels = [], []
    for i, ((name, language), cards) in enumerate(order):
        cards.sort(key=lambda r: (r["value"] is None, -(r["value"] or 0), _number_key(r["Card Number"] or "")))
        pid, copies, total = f"set-{i}", sum(r["count"] for r in cards), worth(cards)
        priced = sum(1 for r in cards if r["each"] is not None)
        best = max((r["each"] for r in cards if r["each"] is not None), default=None)
        code = cards[0]["TCGdex Set"]
        chip = f"worth {money(total)}" if priced else "no Pulse price"
        tiles.append(
            f'<button type="button" class="tile" data-panel="{pid}" aria-expanded="false" '
            f'aria-controls="{pid}" data-set="{e(name.lower())}" data-lang="{e(language)}" '
            f'data-count="{copies}" '
            f'data-value="{total if priced else ""}" data-each="{"" if best is None else best}">'
            f'<span class="count"><b>{copies}</b><small>spare</small></span>'
            f'<span class="tname">{e(name)}</span>'
            f'<span class="meta">{e(code)} · {e(language)} · {len(cards)} card(s)</span>'
            f'<span class="chip">{chip}</span></button>')
        summary = (f"{copies} spare copies of {len(cards)} card(s) · "
                   + (f"worth {money(total)} at Pulse prices" if priced else "no Pulse prices")
                   + (f" ({len(cards) - priced} unpriced)" if priced and priced < len(cards) else ""))
        panels.append(
            f'<div class="panel" id="{pid}" hidden><div class="phead"><div>'
            f'<h3>{e(name)}</h3><p>{e(code)} · {e(language)} · {summary}</p></div>'
            f'<button type="button" class="close" aria-label="Close">×</button></div>'
            f'<ul class="cards">{"".join(_card(r, money) for r in cards)}</ul></div>')
    copies = sum(r["count"] for cards in sets.values() for r in cards)
    total = sum(worth(cards) for cards in sets.values())
    return (f'<section id="bysets"><p class="h2sub">{copies} spare copies in {len(sets)} set(s), worth '
            f'{money(total)} at Pulse prices, bulk left out</p>'
            f'<div class="grid">{"".join(tiles)}</div>{"".join(panels)}'
            '<p class="hint">Pick a set to see its spares\' pictures. Sort and the language '
            'filter work here too; search, the set filter and Hide bulk are for the List and '
            'Pictures views.</p></section>')


def _card(r, money):
    """One spare in a set's panel: its picture (with its rarity badge and the
    copies spare), number, name and Pulse price, each and for every copy."""
    e = html.escape
    name, en, finish = r.get("Card Name") or "", r.get("English Name") or "", r.get("Finish") or ""
    number = r.get("Card Number") or "?"
    small, large = r.get("Picture") or "", r.get("Large Picture") or ""
    lang = "ja" if (r.get("Language") or "").lower() == "japanese" else "en"
    badge = rarity_badge(r.get("Rarity"), lang, r.get("TCGdex Set") or "", number)
    pic = (f'<a class="pic" href="{e(large or small)}" target="_blank" rel="noopener">'
           f'<img data-lazy="{e(small)}" alt="" onerror="this.className=\'broken\'">{badge}</a>'
           if small else f'<a class="pic">{badge}</a>')
    paid = (f"RareCandy purchase price {r['Purchase Price']}" if r.get("Purchase Price")
            else "No purchase price on RareCandy")
    alt = " · ".join(x for x in (en if en and en != name else "", finish) if x)
    if r["each"] is not None:
        title = f'PulseAPI UK market price · {r["hover"]}' if r["hover"] else "PulseAPI UK market price"
        px = (f'<span class="px"><a href="{e(r["url"])}" target="_blank" rel="noopener" '
              f'title="{e(title)}"{" class=old" if r["old"] else ""}><i>Each</i>'
              f'<b>{money(r["each"])}</b></a>'
              f'<span><i>×{r["count"]}</i><b>{money(r["value"])}</b></span></span>')
    else:
        px = '<span class="px"><span><i>Each</i><b>–</b></span></span>'
    return (f'<li class="card" data-count="{r["count"]}" '
            f'data-each="{"" if r["each"] is None else r["each"]}" '
            f'data-value="{"" if r["value"] is None else r["value"]}" '
            f'data-no="{e(number)}" data-name="{e((en or name).lower())}">{pic}'
            f'<span class="copies" title="{e(paid)}">×{r["count"]}</span>'
            f'<span class="no">#{e(number)}</span><span class="cname">{e(name)}</span>'
            f'{f"<span class=alt>{e(alt)}</span>" if alt else ""}{px}</li>')


def write_spares_html(spares, prices, path, min_price=1, overview=None):
    """Write the spares page. `spares` is spares.csv's rows (read_spares),
    `prices` read_spare_prices' result, `overview` the set overview's file
    name to link back to (None for no link). Returns the cards listed."""
    e = html.escape
    sym = SYMBOLS.get(prices.get("currency") or "GBP", (prices.get("currency") or "") + " ")
    money = lambda v: f"{sym}{v:,.2f}"  # noqa: E731
    rows = spare_rows(spares, prices.get("cards", {}), min_price)
    rows.sort(key=lambda r: (r["value"] is None, -(r["value"] or 0)))
    sets = sorted({(r["Set Name"], r["Language"]) for r in rows},
                  key=lambda s: (s[0].lower(), s[1]))

    body = []
    for r in rows:
        name, en = r.get("Card Name") or "", r.get("English Name") or ""
        number = r.get("Card Number") or "?"
        set_key = f'{r["Set Name"]} ({r["Language"]})'
        small, large = r.get("Picture") or "", r.get("Large Picture") or ""
        pic = (f'<a href="{e(large or small)}" target="_blank" rel="noopener">'
               f'<img data-src="{e(small)}" alt="" loading="lazy" '
               f'onerror="this.className=\'broken\'"></a>' if small else "<a></a>")
        # Japanese cards' badges are the code they print (see rarity.py).
        lang = "ja" if (r.get("Language") or "").lower() == "japanese" else "en"
        tags = rarity_badge(r.get("Rarity"), lang, r.get("TCGdex Set") or "", number) + (
               '<span class="tag bulk">Bulk</span>' if r["bulk"] else "")
        alt = " · ".join(x for x in (en if en and en != name else "", r.get("Finish") or "") if x)
        if r["each"] is not None:
            title = f'PulseAPI UK market price · {r["hover"]}' if r["hover"] else "PulseAPI UK market price"
            each = (f'<a href="{e(r["url"])}" target="_blank" rel="noopener" title="{e(title)}"'
                    f'{" class=old" if r["old"] else ""}>{money(r["each"])}</a>')
            value = money(r["value"])
        else:
            why = ("Not priced: PulseAPI's price is the standard print's"
                   if finish_key(r.get("Finish")) not in (None, FINISH_NORMAL)
                   else "No PulseAPI price")
            each, value = f'<span class="none" title="{e(why)}">–</span>', '<span class="none">–</span>'
        paid = e(r.get("Purchase Price") or "–")
        label, finish = en or name, r.get("Finish") or ""
        line = (f'{label}{f" ({name})" if en and en != name else ""}'
                f'{f" [{finish}]" if finish else ""} · '
                f'{r["Set Name"]} {r["TCGdex Set"]} #{number} · {r["Language"]} · ×{r["count"]}'
                + (f' · ~{money(r["each"])} each' if r["each"] is not None else ""))
        search = " ".join([name, en, number, number.lstrip("0"), r["Set Name"], r["TCGdex Set"],
                           r["Language"], r.get("Finish") or ""]).lower()
        body.append(
            f'<tr class="{"bulk" if r["bulk"] else ""}" data-set="{e(set_key)}" '
            f'data-lang="{e(r["Language"])}" '
            f'data-search="{e(search)}" data-name="{e(label.lower())}" data-no="{e(number)}" '
            f'data-count="{r["count"]}" data-each="{"" if r["each"] is None else r["each"]}" '
            f'data-value="{"" if r["value"] is None else r["value"]}" data-line="{e(line)}">'
            f'<td class="pic">{pic}</td>'
            f'<td><span class="cname">{e(name)}</span>{tags}'
            f'{f"<span class=alt>{e(alt)}</span>" if alt else ""}'
            f'<span class="where">{e(r["Set Name"])} #{e(number)}</span></td>'
            f'<td class="set">{e(r["Set Name"])}<small>{e(r["TCGdex Set"])} #{e(number)} · '
            f'{e(r["Language"])}</small></td>'
            f'<td class="num qty">×{r["count"]}</td><td class="num each">{each}</td>'
            f'<td class="num value">{value}</td><td class="num paid">{paid}</td></tr>')

    copies = sum(r["count"] for r in rows)
    worth = sum(r["value"] or 0 for r in rows)
    kept = sum(r["value"] or 0 for r in rows if not r["bulk"])
    priced = sum(1 for r in rows if r["each"] is not None)
    stats = "".join(f'<div class="stat"><b>{v}</b><span>{label}</span></div>' for v, label in (
        (copies, "spare copies"), (len(rows), "cards"), (money(worth), "worth in all"),
        (money(kept), "without bulk")))
    options = "".join(f'<option value="{e(f"{n} ({lang})")}">{e(n)} ({e(lang)})</option>'
                      for n, lang in sets)
    by_lang = {}
    for r in rows:
        by_lang[r["Language"]] = by_lang.get(r["Language"], 0) + r["count"]
    # Small toggle buttons, EN, JP, CN, KR; none pressed is every language.
    order = list(LANGUAGE_CODES)
    languages = "".join(
        f'<button type="button" data-lang="{e(lang)}" aria-pressed="false" title="{e(lang)} only">'
        f'{e(LANGUAGE_CODES.get(lang.lower(), lang[:2].upper()))}</button>'
        for lang in sorted(by_lang, key=lambda k: (k.lower() not in order,
                                                   order.index(k.lower()) if k.lower() in order else 0, k)))
    asof = f" from {prices['asof']}" if prices.get("asof") else ""
    back = f' · <a href="{e(overview)}">Missing cards</a>' if overview else ""
    unpriced = len(rows) - priced
    note = (f"{unpriced} card(s) have no price: PulseAPI sends none for some commons, "
            "has no promos from some sets, and reverse holos aren't looked up. "
            if unpriced else "")
    by_set = _by_set(rows, money)
    page = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>Spares</title><style>{STYLE}{BADGE_CSS}</style></head>'
        f'<body class="pics" data-cur="{e(sym)}"><main>'
        '<header class="top"><div class="intro"><h1>Spares</h1>'
        f'<p class="sub">Cards owned more than once, priced at PulseAPI\'s UK market price for a '
        f'near-mint copy{e(asof)} · updated {datetime.datetime.now():%d %b %Y, %H:%M}{back}</p></div>'
        f'<div class="stats">{stats}</div></header>'
        '<div class="controls">'
        '<div class="seg" role="radiogroup" aria-label="View">'
        + "".join(f'<label><input type="radio" name="view" value="{v}"'
                  f'{" checked" if v == "list" else ""}><span>{label}</span></label>'
                  for v, label in (("list", "List"), ("gallery", "Pictures"),
                                   *((("sets", "By set"),) if by_set else ())))
        + '</div>'
        '<input type="search" id="q" placeholder="Search name, number or set" aria-label="Search">'
        f'{f"<div class=langs role=group aria-label=Language>{languages}</div>" if len(by_lang) > 1 else ""}'
        f'<select id="set" aria-label="Set"><option value="">All sets</option>{options}</select>'
        '<select id="sort" aria-label="Sort"><option value="value">Most valuable</option>'
        '<option value="each">Highest price each</option><option value="count">Most copies</option>'
        '<option value="set">Set and number</option><option value="name">Name</option></select>'
        '<label class="switch"><input type="checkbox" id="bulk"><i></i>Hide bulk</label>'
        '<label class="switch thumbs"><input type="checkbox" id="pics" checked><i></i>Thumbnails'
        '</label>'
        '<button type="button" class="copy" id="copy">Copy list</button></div>'
        f'{by_set}'
        '<div id="listing"><p class="showing" id="showing"></p>'
        '<div class="wrap"><table><thead><tr><th class="pic"></th><th>Card</th><th class="set">Set</th>'
        '<th class="num">Spare</th><th class="num">Each</th><th class="num">Total</th>'
        '<th class="num paid">Paid</th></tr></thead>'
        f'<tbody>{"".join(body)}</tbody></table>'
        f'{"" if rows else "<p class=empty>No spares yet.</p>"}</div>'
        f'<p class="note">Bulk is a card in a set\'s main numbering (not one numbered past it, '
        f'like ARs and SARs) worth '
        f'{money(Decimal(str(min_price)))} or less, or with no price. {note}'
        'Prices marked * are the last PulseAPI sent, as it sent none this time. Paid is '
        'RareCandy\'s purchase price, in whatever currency it was entered in. '
        '<b>Copy list</b> copies the cards shown, one per line.</p></div>'
        f'</main><script>{SCRIPT}</script></body></html>')
    ensure_parent(path)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(tmp, path)
    return len(rows)


def build(spares_path, prices_path, out, min_price=1, overview="missing_cards.html"):
    """Read the CSVs and write the page; returns the cards listed, or None
    when there's no spares.csv to build from."""
    if not os.path.isfile(spares_path):
        return None
    return write_spares_html(read_spares(spares_path), read_spare_prices(prices_path), out,
                             min_price, overview)


def main(argv=None):
    p = argparse.ArgumentParser(description="Write the spares page from missing_cards.py's "
                                            "spares.csv and price_search.py's spare_prices.csv.")
    p.add_argument("--spares", default=data_path(SPARES_NAME),
                   help="Spares listed by missing_cards.py (default: %(default)s).")
    p.add_argument("--prices", default=data_path(SPARE_PRICES_NAME),
                   help="Their PulseAPI prices from price_search.py (default: %(default)s).")
    p.add_argument("--out", default=data_path(PAGE_NAME),
                   help="Page to write (default: %(default)s).")
    p.add_argument("--min-price", type=float, default=1, metavar="AMOUNT",
                   help="Base cards worth this or less each count as bulk (default: %(default)g).")
    args = p.parse_args(argv)
    n = build(args.spares, args.prices, args.out, args.min_price)
    if n is None:
        raise SystemExit(f"No {args.spares}: run missing_cards.py first.")
    print(f"Wrote {n} spare card(s) to {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
