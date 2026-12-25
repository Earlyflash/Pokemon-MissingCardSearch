#!/usr/bin/env python3
"""
Pokémon TCG Missing Card Finder
-------------------------------
Works out which cards you're missing from each set you collect, by comparing
a RareCandy portfolio export against TCGdex's full card list for each set.

Nothing here re-implements work the sibling tools already do:

  * The RareCandy export is produced by RareCandyExporter (vendored as a git
    submodule under vendor/RareCandyExporter and run unchanged), or you can
    pass a CSV you already exported with it.
  * TCGdex set lookup reuses pokemon-binder-cover-tool's binder_cover.py
    (vendored under vendor/pokemon-binder-cover-tool) -- its set search,
    HTTP fetch helper and dataset constants are imported, not copied.

Usage examples:

  python missing_cards.py --csv earlyflash.csv
  python missing_cards.py --profile Earlyflash --out missing_cards.csv
  python missing_cards.py --csv earlyflash.csv --set "MEGA Dream ex" --set "Abyss Eye"

Run `python missing_cards.py --help` for the full flag list.
"""
import argparse
import concurrent.futures
import csv
import datetime
import html
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

from data_dir import data_path, ensure_parent, pages_path

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BINDER_TOOL_DIR = os.path.join(SCRIPT_DIR, "vendor", "pokemon-binder-cover-tool")
EXPORTER_DIR = os.path.join(SCRIPT_DIR, "vendor", "RareCandyExporter")
DEFAULT_SET_MAP = os.path.join(SCRIPT_DIR, "set_map.json")
DEFAULT_ORDERED = data_path("ordered.txt")
DEFAULT_SESSION = data_path(".rarecandy-session.json")
# English names already found, so each card is only looked up once.
DEFAULT_NAMES_CACHE = data_path(".english_names.json")
# Rarities already found, likewise.
DEFAULT_RARITIES_CACHE = data_path(".rarities.json")
# Where wants_list.py and price_search.py cache what they download.
DEFAULT_PRICE_CACHE = data_path(".price_cache")

if not os.path.isfile(os.path.join(BINDER_TOOL_DIR, "binder_cover.py")):
    sys.exit("vendor/pokemon-binder-cover-tool is empty -- run "
             "`git submodule update --init` first.")
# binder_cover, with Pillow stood in for if it isn't installed.
from vendor_binder import binder_cover  # noqa: E402
from binder_cover import TCGDEX_BASE, TCGDEX_LANGS  # noqa: E402
from marketplaces.base import FINISH_NORMAL, FINISHES, SearchContext, finish_key  # noqa: E402
from marketplaces.cardmarket import (PLUGIN as CARDMARKET, PRODUCTS_URL,  # noqa: E402
                                     card_variants, product_id)
from card_prices import SPARE_PRICES_NAME, prices_block, prices_for, cache_reverse_pictures, read_spare_prices  # noqa: E402
from rarity import BADGE_CSS, rarity_badge, rarity_column  # noqa: E402
from spares_page import LANGUAGE_CODES, write_spares_html  # noqa: E402
from binder_page import PAGE_NAME as BINDER_HTML_NAME, PICTURE_SUFFIXES, WHOLE_PICTURE, write_binder_html  # noqa: E402
from distribution_page import (CARDS_NAME as DISTRIBUTION_CARDS_NAME,  # noqa: E402
                               COLUMNS as DISTRIBUTION_COLUMNS, CSV_NAME as DISTRIBUTION_NAME,
                               PAGE_NAME as DISTRIBUTION_HTML_NAME, SET_RARITIES_NAME,
                               build as build_distribution)
import site_nav  # noqa: E402
from ordered import card_key, default_arrived_path, prune_arrived, read_ordered_shops  # noqa: E402

# RareCandyExporter writes a full language name per card (detected from the
# card's scrydex image URL). These are the only TCGdex datasets whose card list
# is used for each: Japanese, Chinese and Korean sets are numbered differently
# from each other and from English ones, so another dataset's list would
# report the wrong cards as missing (e.g. zh-tw's S10b list stops at #71, so
# a Japanese S10b #079 looked unowned). Languages TCGdex's five binder-tool datasets
# don't cover (German, French, ...) share the English print run's card list,
# so they use "en".
LANGUAGE_TO_TCGDEX = {
    "english": ("en",),
    "japanese": ("ja",),
    "chinese": ("zh-tw", "zh-cn"),
    "korean": ("ko",),
}

OUT_COLUMNS = ["Set Name", "TCGdex Set", "Language", "Card Number", "Card Name", "TCGdex Card ID",
               "English Name"]
PRINTS_NAME = "missing_prints.csv"
SPARES_NAME = "spares.csv"
SPARES_COLUMNS = [*OUT_COLUMNS, "Finish", "Spares", "Purchase Price", "Base Set", "Picture",
                  "Large Picture", "Rarity"]
SPARES_HTML_NAME = "spares.html"
# Every card the binder page shows, for price_search.py to price.
BINDER_CARDS_NAME = "binder_cards.csv"
HTML_NAME = "missing_cards.html"

# TCGdex has pictures for English cards but none for Japanese ones, which
# scrydex (where RareCandy's own card pictures come from) has under
# "<set id>_ja-<number>".
SCRYDEX_IMAGES = "https://images.scrydex.com/pokemon"

# English names for the series TCGdex's Japanese sets are in (by series id),
# for grouping the set overview; other datasets' series are named in English.
JA_SERIES_NAMES = {
    "PMCG": "Base", "neo": "Neo", "VS": "VS", "web": "Web", "e": "E-Card", "ADV": "ADV",
    "PCG": "PCG", "L": "Legend", "XY": "XY", "XYb": "XY BREAK", "SM": "Sun & Moon",
    "S": "Sword & Shield", "SV": "Scarlet & Violet", "M": "Mega Evolution",
}


# ------------------------------------------------------ RareCandy export --

# How many times to try the export with MEGA Dream ex finishes before
# exporting without them. It reads them from RareCandy's API, but if that
# fails it scrapes each M2a card's page in turn, and now and then a page
# navigates mid-read ("Execution context was destroyed", at card 50 of 193 on
# 2026-11-29) though the login is fine; the next try usually works.
VARIANT_EXPORT_TRIES = 3
# What export.js says when it has to scrape the finishes (the API failed)
# and the cached RareCandy login no longer works.
LOGIN_NEEDED = "requires being signed in to rarecandy.com"


def run_variant_export(cmd):
    """Run the export with finishes once, its output shown as usual. Returns
    (succeeded, the error line export.js ended with, or "")."""
    proc = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
    sys.stderr.write(proc.stderr)
    lines = [l for l in proc.stderr.splitlines() if l.strip()]
    errors = [l for l in lines if l.startswith("Export failed:")]
    return proc.returncode == 0, (errors or lines or [""])[-1].strip()


def run_exporter(profile, out_csv, extra_args=(), headful=False):
    """Run RareCandyExporter's export.js as-is to produce `out_csv`.

    It asks for each MEGA Dream ex card's finishes too (--m2a-variants).
    RareCandy's API gives them to anyone; only if that fails does export.js
    scrape them, which needs a RareCandy login (cached in the --cookies file;
    `headful` opens a browser to log in). That's tried up to
    VARIANT_EXPORT_TRIES times, unless the login has expired; if it still
    fails, it exports again without them."""
    export_js = os.path.join(EXPORTER_DIR, "export.js")
    if not os.path.isfile(export_js):
        sys.exit("vendor/RareCandyExporter is empty -- run `git submodule update --init` first.")
    if not os.path.isdir(os.path.join(EXPORTER_DIR, "node_modules")):
        sys.exit("RareCandyExporter's dependencies aren't installed -- run `npm install` "
                 "in vendor/RareCandyExporter first.")
    node = shutil.which("node")
    if not node:
        sys.exit("Node.js 18+ is needed to run RareCandyExporter (`node` not found on PATH).")
    ensure_parent(out_csv)
    if "--cookies" not in extra_args:
        # Keep the RareCandy login with your other files, not in the repo.
        extra_args = [*extra_args, "--cookies", DEFAULT_SESSION]
    cmd = [node, export_js, profile, os.path.abspath(out_csv), *extra_args]
    # --headful only matters if the API fails and the page is scraped.
    variant_cmd = [*cmd, "--m2a-variants", *(["--scrape", "--headful"] if headful else [])]
    error = ""
    for attempt in range(1, VARIANT_EXPORT_TRIES + 1):
        print(f"[export] Running RareCandyExporter: {' '.join(variant_cmd[1:])}", flush=True)
        ok, error = run_variant_export(variant_cmd)
        if ok:
            return
        if LOGIN_NEEDED in error:
            print("[export] RareCandy's API failed and the RareCandy login has expired, so MEGA "
                  "Dream ex finishes aren't exported: run with --headful to sign in again.", flush=True)
            break
        if attempt < VARIANT_EXPORT_TRIES:
            print(f"[export] The export with MEGA Dream ex finishes failed (try {attempt} of "
                  f"{VARIANT_EXPORT_TRIES}); trying again.", flush=True)
    else:
        print(f"[export] The export with MEGA Dream ex finishes failed {VARIANT_EXPORT_TRIES} times "
              f"({error or 'no error given'}); exporting without them.", flush=True)
    print(f"[export] Running RareCandyExporter: {' '.join(cmd[1:])}")
    result = subprocess.run(cmd)
    if result.returncode != 0:
        sys.exit(f"RareCandyExporter failed (exit code {result.returncode}).")


def normalize_number(raw):
    """Canonical form of a card number for comparing RareCandy against TCGdex:
    drops a leading '#' and any '/total' suffix, uppercases, and strips leading
    zeros from each digit run -- so '#076', '76/193' and TCGdex's '076' all
    become '76', and 'TG01' matches 'tg1'."""
    s = str(raw or "").strip().lstrip("#").split("/")[0].strip().upper()
    return re.sub(r"\d+", lambda m: str(int(m.group())), s)


# RareCandy gives basic Energy no card number ("Basic Fire Energy" with a
# blank #), where TCGdex numbers them by type in sets that list them (M6a's
# FIR, GRA, ...), so the name stands in for the number.
BASIC_ENERGY_NUMBERS = {
    "grass": "GRA", "fire": "FIR", "water": "WAT", "lightning": "LIG", "psychic": "PSY",
    "fighting": "FIG", "darkness": "DAR", "metal": "MET",
}


def basic_energy_number(product_name):
    """TCGdex's number for a basic Energy RareCandy names "Basic <Type> Energy",
    or "" for any other card."""
    m = re.fullmatch(r"basic (\w+) energy", (product_name or "").strip().lower())
    return BASIC_ENERGY_NUMBERS.get(m.group(1), "") if m else ""


def read_owned(csv_path, finishes=None, copies=None, rarities=None, language_of=None):
    """Read a RareCandyExporter CSV. Returns {(set_name, language): set of
    normalized card numbers owned}. Rows with no set name or card number
    (untracked cards) can't be matched to a set list, so they're skipped,
    except basic Energy, numbered by type (see BASIC_ENERGY_NUMBERS).

    Pass a dict as `finishes` to also get {(set_name, language): {number:
    set of finish keys}} in it, for sets where the export gives any row a
    Material/Finish (MEGA Dream ex, exported with --m2a-variants). A row
    there with no finish adds None to its number's set.

    Pass a dict as `copies` to also get {(set_name, language): {(number,
    finish key or None): {"raw": copies ungraded, "graded": copies graded,
    "paid": the first purchase price given, "finish": the export's
    wording}}}, for working out spares (see find_missing).

    Pass a dict as `rarities` to also get {(set_name, language): {number:
    the export's rarity code ("C", "DR", "SAR", ...)}}, for the binder
    page's holo cards (see is_holo).

    `language_of` corrects the export's languages (see language_fixer)."""
    owned, seen = {}, {}
    skipped = 0
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            set_name = (row.get("Set Name") or "").strip()
            number = (normalize_number(row.get("Card Number"))
                      or basic_energy_number(row.get("Product Name")))
            if not set_name or not number:
                skipped += 1
                continue
            try:
                quantity = int(float(row.get("Quantity") or 1))
            except ValueError:
                quantity = 1
            if quantity <= 0:
                continue
            language = (row.get("Language") or "").strip() or "English"
            if language_of:
                language = language_of(set_name, language)
            if copies is not None:
                finish = (row.get("Material/Finish") or "").strip()
                got = copies.setdefault((set_name, language), {}).setdefault(
                    (number, finish_key(finish)),
                    {"raw": 0, "graded": 0, "paid": None, "finish": finish or None})
                got["graded" if (row.get("Grading Company") or "").strip() else "raw"] += quantity
                got["paid"] = got["paid"] or (row.get("Purchase Price") or "").strip() or None
            owned.setdefault((set_name, language), set()).add(number)
            rarity = (row.get("Rarity") or "").strip()
            if rarities is not None and rarity:
                rarities.setdefault((set_name, language), {})[number] = rarity
            seen.setdefault((set_name, language), {}).setdefault(number, set()).add(
                finish_key(row.get("Material/Finish")))
    if finishes is not None:
        finishes.update({k: v for k, v in seen.items()
                         if any(f for got in v.values() for f in got)})
    if skipped:
        print(f"[export] Skipped {skipped} row(s) with no set name or card number.")
    return owned


# ------------------------------------------------------------ set lookup --

def load_set_map(path):
    """Load the RareCandy set name -> TCGdex set code overrides. Shape:
    {"Japanese": {"MEGA Dream ex": "m2a"}, "Any": {"Some Set": "xy1"}} --
    language-specific entries win over "Any", and --map (stored under "cli")
    wins over both."""
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {lang.lower(): {k.lower(): v for k, v in names.items()}
            for lang, names in data.items() if isinstance(names, dict)}


def mapped_code(set_map, set_name, language):
    key = set_name.lower()
    for lang in ("cli", language.lower(), "any"):
        code = set_map.get(lang, {}).get(key)
        if code:
            return code
    return None


_LISTING_CACHE = {}


def _set_listing(lang):
    """TCGdex's set list for one dataset, fetched once per run."""
    if lang not in _LISTING_CACHE:
        listing = binder_cover._fetch_json(f"{TCGDEX_BASE}/{lang}/sets")
        if listing is None:
            return []  # don't cache a failure
        _LISTING_CACHE[lang] = listing
    return _LISTING_CACHE[lang]


def _exact_match(value, field, langs=TCGDEX_LANGS):
    """Set id whose `field` ("id" or "name") equals `value` exactly (case-
    insensitive) in any dataset, from the cached listings, trying `langs` in
    order. binder_cover's _find_set_id re-fetches every listing per call and
    only does substring name matching, which calls "Mega Evolution" ambiguous
    next to "Mega Evolution Black Star Promos"; an exact match settles that
    without a manual mapping, and _find_set_id stays the fallback."""
    needle = value.strip().lower()
    for lang in langs:
        hits = {s["id"] for s in _set_listing(lang)
                if s.get("id") and str(s.get(field, "")).strip().lower() == needle}
        if len(hits) == 1:
            return hits.pop()
    return None


def resolve_set_id(set_name, language, set_map):
    """TCGdex set id for a RareCandy set name, or None. Order: set_map.json
    override, exact name match, then binder_cover's code/name search.

    The cards' own language's datasets are searched first, as the same name
    can be a different set in each: English "30th Celebration" is TCGdex's
    en "30th", where the ja dataset calls M6a "30th CELEBRATION"."""
    own = tcgdex_langs_for(language)
    langs = (*own, *(lang for lang in TCGDEX_LANGS if lang not in own))
    code = mapped_code(set_map, set_name, language)
    if code:
        return _exact_match(code, "id", langs) or code
    return _exact_match(set_name, "name", langs) or binder_cover._find_set_id(set_name)


def series_name(detail, lang):
    """The English name of the series a TCGdex set is in ("Scarlet &
    Violet", ...), or "Other"."""
    serie = detail.get("serie") or {}
    if lang == "ja" and serie.get("id") in JA_SERIES_NAMES:
        return JA_SERIES_NAMES[serie["id"]]
    return serie.get("name") or "Other"


def tcgdex_langs_for(language):
    return LANGUAGE_TO_TCGDEX.get(language.lower(), ("en",))


def fetch_card_list(set_id, language):
    """The set's full card list from the TCGdex dataset matching the cards'
    print language (never another language's -- see LANGUAGE_TO_TCGDEX).
    Returns (cards, tcgdex_lang_used, set_detail) or (None, None, None)."""
    for lang in tcgdex_langs_for(language):
        detail = binder_cover._fetch_json(f"{TCGDEX_BASE}/{lang}/sets/{set_id}")
        if detail and detail.get("cards"):
            return detail["cards"], lang, detail
    return None, None, None


# ------------------------------------------------------ Scrydex fallback --

# TCGdex adds new Japanese sets weeks after release (M7 was out on
# 2026-11-27 and still missing a fortnight later), but scrydex -- where
# RareCandy's own card data comes from -- has them on release day. Its
# expansion page lists every card; the slug before the code is ignored.
SCRYDEX_SETS = "https://scrydex.com/pokemon/expansions/set"
SCRYDEX_CARD = re.compile(
    r'data-id="(?P<code>[a-z0-9.]+_ja)-(?P<num>[A-Za-z0-9]+)".*?'
    r'<span class="text-body-12 text-white text-center">(?P<name>[^<]*)</span>', re.S)


def _fetch_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "pokemon-missing-card-search/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8")
    except (OSError, http.client.HTTPException, UnicodeDecodeError):
        return None


def parse_scrydex_set(page, set_id):
    """(cards, detail) in TCGdex's shape from a scrydex expansion page, or
    (None, None). Cards get TCGdex-style ids ("M7-022") so ordered.txt keys
    still match once TCGdex has the set, and their English name as both
    name and name_en (scrydex has no Japanese names). detail has cardCount,
    releaseDate and serie where the page gives them."""
    code = f"{set_id.lower()}_ja"
    cards, seen = [], set()
    for m in SCRYDEX_CARD.finditer(page or ""):
        num = m.group("num").upper()
        if m.group("code") != code or num in seen:
            continue
        seen.add(num)
        local = f"{int(num):03d}" if num.isdigit() else num
        name = re.sub(r"\s*#\S+$", "", html.unescape(m.group("name"))).strip()
        cards.append({"id": f"{set_id}-{local}", "localId": local, "name": name,
                      "name_en": name or None})
    if not cards:
        return None, None
    detail = {"cardCount": {"total": len(cards)}}
    info = re.search(r'"series":"(?P<series>[^"]*)","code":"' + re.escape(set_id)
                     + r'","total":(?P<total>\d+),"printed_total":(?P<official>\d+)'
                     r'.*?"release_date":"(?P<date>[\d/]+)"', html.unescape(page))
    if info:
        detail["cardCount"]["official"] = int(info["official"])
        detail["releaseDate"] = info["date"].replace("/", "-")
        detail["serie"] = {"name": info["series"]}
    return cards, detail


def fetch_scrydex_list(set_id, language):
    """The card list from scrydex, for a Japanese set TCGdex doesn't have
    yet. Returns (cards, "ja", detail) or (None, None, None)."""
    if language.lower() != "japanese":
        return None, None, None
    cards, detail = parse_scrydex_set(
        _fetch_text(f"{SCRYDEX_SETS}/{set_id.lower()}_ja"), set_id)
    return (cards, "ja", detail) if cards else (None, None, None)


# ------------------------------------------------------- English names --

def _cardmarket_base_name(name):
    """Cardmarket disambiguates same-named Pokémon with their attack names in
    brackets ("Tangela [Poison Powder | Hook]"), sometimes mid-name ("... [...]
    Energy"); drop just the bracket group and keep the rest, including any
    parenthetical like "Pikachu (Top Deck)"."""
    return " ".join(re.sub(r"\s*\[[^\]]*\]", "", name or "").split())


def _read_names_cache(path):
    try:
        with open(path, encoding="utf-8") as f:
            names = json.load(f)
        return names if isinstance(names, dict) else {}
    except (OSError, ValueError):
        return {}


def cardmarket_products():
    """Cardmarket's public product list (~14 MB), or None if it can't be
    read. It names every product in English, Japanese prints included, and
    TCGdex's card records carry the Cardmarket product id, so together they
    give an English name for cards TCGdex only has in Japanese (or
    Chinese/Korean). It's kept in the cache wants_list.py and price_search.py
    use, so it's only downloaded again when Cardmarket has changed it."""
    try:
        return SearchContext(CARDMARKET, cache_dir=DEFAULT_PRICE_CACHE).fetch(
            PRODUCTS_URL, as_json=True, timeout=120)
    except Exception as e:  # noqa: BLE001 -- names are optional, so carry on without
        print(f"[warning] {PRODUCTS_URL}: {e}")
        return None


def add_english_names(results, cache_path=None, spares_only=()):
    """Set c["name_en"] on every card (see find_missing's "cards"), missing
    card and spare in `results`, and on just the spares of those in
    `spares_only`. English-dataset cards already
    have it; for the rest it's looked up via each card's Cardmarket product
    (one TCGdex request per card, run concurrently, plus Cardmarket's product
    list: see cardmarket_products). Cards it can't resolve are left with name_en None.

    A card's name doesn't change, so names found are kept in `cache_path`
    (JSON, {"<lang>/<card id>": name}) and only cards not in it are looked
    up. Cards not found aren't kept, so they're tried again next run (a
    network hiccup, or a set too new for TCGdex to link to Cardmarket)."""
    cache = _read_names_cache(cache_path) if cache_path else {}
    todo, prints = [], {}
    # Every card of the set, owned too, for the binder page's tooltips.
    cards = [(r, c) for r in results
             for c in [*r["missing"], *r.get("prints", ()), *r.get("spares", ()),
                       *r.get("cards", ())]]
    cards += [(r, c) for r in spares_only for c in r.get("spares", ())]
    for r, c in cards:
        if r["tcgdex_lang"] == "en" or r.get("source") == "scrydex":
            # scrydex's names are English already (see parse_scrydex_set).
            c["name_en"] = c.get("name")
        else:
            c["name_en"] = None
            # A card missing in several finishes is looked up once.
            key = (r["tcgdex_lang"], c.get("id"))
            cached = cache.get("/".join(key))
            if cached:
                c["name_en"] = cached
                continue
            if key not in prints:
                todo.append((r["tcgdex_lang"], c))
            prints.setdefault(key, []).append(c)
    if not todo:
        return

    print(f"\n[names] Looking up English names for {len(todo)} card(s) via Cardmarket...")
    products = cardmarket_products()
    if not products:
        print("[warning] Couldn't download Cardmarket's product list, so English names "
              "are left blank.")
        return
    names = {p["idProduct"]: p.get("name") for p in products.get("products", [])
             if p.get("idProduct") is not None}

    def lookup(item):
        lang, c = item
        detail = binder_cover._fetch_json(f"{TCGDEX_BASE}/{lang}/cards/{c.get('id')}")
        return (lang, c.get("id")), _cardmarket_base_name(names.get(product_id(detail))) or None

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for key, name_en in pool.map(lookup, todo):
            for c in prints[key]:
                c["name_en"] = name_en
            if name_en:
                cache["/".join(key)] = name_en
    found = sum(1 for _, c in todo if c["name_en"])
    if found < len(todo):
        print(f"[names] Found {found}/{len(todo)}; the rest couldn't be fetched from TCGdex or "
              "have no Cardmarket product there yet, and will be tried again next run.")
    if cache_path and found:
        ensure_parent(cache_path)
        tmp = f"{cache_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(tmp, cache_path)


# ------------------------------------------------------------ rarities --

def unrated_cards(results, rarities):
    """[(result, card)] for the owned cards the export gives no rarity
    (`rarities` is read_owned's), for add_rarities."""
    return [(r, c) for r in results for c in r.get("cards", ())
            for number in [normalize_number(c.get("localId"))]
            if number in r["owned_numbers"]
            and not rarities.get((r["set_name"], r["language"]), {}).get(number)]


def add_rarities(results, cache_path=None, spares_only=(), also=()):
    """Set c["rarity"] on every missing card and spare in `results`, on
    just the spares of those in `spares_only`, and on the cards in `also`
    (see unrated_cards): TCGdex's name for it
    ("Common", "Special illustration rare", ...), or None where TCGdex
    hasn't given the card one (common in Japanese sets). TCGdex's set
    listing doesn't carry rarity, so it's one request per card, run
    concurrently. Rarities found are kept in `cache_path` (JSON,
    {"<lang>/<card id>": rarity}) like English names (see add_english_names),
    so only new cards, and ones TCGdex had no rarity for, are looked up."""
    cache = _read_names_cache(cache_path) if cache_path else {}
    todo, cards = [], {}
    seen = [(r, c) for r in results for c in [*r["missing"], *r.get("spares", ())]]
    seen += [(r, c) for r in spares_only for c in r.get("spares", ())]
    seen += also
    for r, c in seen:
        key = (r["tcgdex_lang"], c.get("id"))
        c["rarity"] = cache.get("/".join(key))
        # TCGdex has no cards for a set scrydex stood in for.
        if c["rarity"] or not c.get("id") or r.get("source") == "scrydex":
            continue
        if key not in cards:
            todo.append(key)
        cards.setdefault(key, []).append(c)
    if not todo:
        return

    print(f"\n[rarity] Looking up the rarity of {len(todo)} card(s) on TCGdex...")

    def lookup(key):
        detail = binder_cover._fetch_json(f"{TCGDEX_BASE}/{key[0]}/cards/{key[1]}")
        rarity = (detail or {}).get("rarity")
        # TCGdex sometimes says "None" for a card it hasn't given a rarity.
        return key, rarity if rarity and rarity.lower() != "none" else None

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for key, rarity in pool.map(lookup, todo):
            for c in cards[key]:
                c["rarity"] = rarity
            if rarity:
                cache["/".join(key)] = rarity
    found = sum(1 for key in todo if cards[key][0]["rarity"])
    if found < len(todo):
        print(f"[rarity] Found {found}/{len(todo)}; TCGdex has no rarity for the rest yet, "
              "so they'll be tried again next run.")
    if cache_path and found:
        ensure_parent(cache_path)
        tmp = f"{cache_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(tmp, cache_path)


# ------------------------------------------------------------- diffing --

def _sort_key(number):
    """Numbers first in numeric order, then lettered ones (TG01, SV001, ...)."""
    m = re.match(r"^(\D*)(\d*)(.*)$", number)
    prefix, digits, rest = m.groups()
    return (prefix != "", prefix, int(digits) if digits else 0, rest)


def card_prints(cards, lang):
    """{card id: card_variants()} for every card in the list that has
    reverse holos, one TCGdex request per card."""
    def one(c):
        detail = binder_cover._fetch_json(f"{TCGDEX_BASE}/{lang}/cards/{c.get('id')}")
        return c.get("id"), card_variants(detail)
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        return {card_id: prints for card_id, prints in pool.map(one, cards) if prints}


def missing_prints(listed, finishes, prints):
    """For a set whose export says each copy's finish: (each print not owned
    of every card with reverse holos, as card dicts with "finish" and
    "finish_name" added -- so a card owned only as a reverse holo still has
    its normal print listed -- and the numbers of owned cards whose finish
    the export didn't give, which are counted as normal). `finishes` is
    {number: set of finish keys owned}. Cards with a single print are left
    to the plain card-number check."""
    missing, unknown = [], []
    for number, c in listed.items():
        variants = prints.get(c.get("id"))
        if not variants or number not in finishes:
            continue
        got = finishes[number]
        if None in got:
            unknown.append(number)
            got = (got - {None}) | {FINISH_NORMAL}
        missing += [{**c, "finish": key, "finish_name": name}
                    for key, name, _ in variants if key not in got]
    return missing, unknown


def find_missing(owned, set_map, finishes=None, copies=None):
    """Returns (results, unmatched). results is one dict per (set, language)
    group: set_name, language, set_id, tcgdex_lang, total, owned_count,
    missing (list of TCGdex card dicts: cards with no copy owned), prints
    (the same, but print by print where that was checked; see below),
    unknown_owned (owned numbers TCGdex doesn't list), series (see
    series_name), released (the set's release date, "" if unknown), card_keys
    (ordered.card_key of every card, and of every print checked, that TCGdex
    lists for the set). unmatched is [(set_name, language, reason)].

    For groups in `finishes` (see read_owned), prints counts every print of
    a card with reverse holos separately: each one not owned, its "finish"
    set. That's for the wants list only: missing, completion and the store
    search still go by card, any print.

    With `copies` (see read_owned), each result also has "spares": the
    TCGdex card dicts of cards owned more than once, with "spares" (copies
    beyond the one kept; a graded copy can be the one kept, but is never a
    spare), "paid" (the export's purchase price, as text), "base" (True
    for a card numbered within the set's printed count, i.e. not a secret
    rare) and, where the export says which finish the copies are, "finish"
    and "finish_name" added."""
    finishes, copies = finishes or {}, copies or {}
    results, unmatched = [], []
    for (set_name, language) in sorted(owned, key=lambda k: (k[0].lower(), k[1])):
        numbers = owned[(set_name, language)]
        print(f"\n[set] {set_name} ({language}, {len(numbers)} owned)")
        set_id = resolve_set_id(set_name, language, set_map)
        if not set_id:
            reason = "no TCGdex set found"
            if language.lower() != "english":
                # RareCandy names non-English sets in English, but TCGdex only
                # has their local-language name, so these need a mapping.
                reason += (f" (TCGdex only has {language} set names, so add the set "
                           "code to set_map.json)")
            unmatched.append((set_name, language, reason))
            continue
        cards, lang_used, detail = fetch_card_list(set_id, language)
        source = "tcgdex"
        if not cards:
            cards, lang_used, detail = fetch_scrydex_list(set_id, language)
            source = "scrydex"
            if cards:
                print(f"[set] TCGdex has no {language} card list for '{set_id}' yet, "
                      f"so using scrydex's ({len(cards)} cards).")
        if not cards:
            unmatched.append((set_name, language,
                              f"matched TCGdex set '{set_id}', but neither TCGdex nor "
                              f"scrydex has a {language} card list for it"))
            continue

        listed = {normalize_number(c.get("localId")): c for c in cards}
        missing = sorted((c for n, c in listed.items() if n not in numbers),
                         key=lambda c: _sort_key(normalize_number(c.get("localId"))))
        by_print, prints, owned_finishes = missing, {}, {}
        keys = [card_key(c.get("id")) for c in listed.values() if c.get("id")]
        if (set_name, language) in finishes:
            print(f"[set] Checking every print of {len(listed)} card(s) for the wants list: "
                  "the export says which finish each copy is...")
            prints = card_prints(listed.values(), lang_used)
            # Missing cards with reverse holos come back as every print.
            owned_finishes = {**{n: set() for n in listed if n not in numbers},
                              **finishes[(set_name, language)]}
            found, no_finish = missing_prints(listed, owned_finishes, prints)
            order = {key: i for i, key in enumerate((None, *FINISHES))}
            by_print = sorted([c for c in missing if c.get("id") not in prints] + found,
                              key=lambda c: (_sort_key(normalize_number(c.get("localId"))),
                                             order.get(c.get("finish"), 0)))
            keys += [card_key(i, key) for i, variants in prints.items() for key, _, _ in variants]
            if no_finish:
                print(f"[set] {len(no_finish)} card(s) owned with no finish in the export, "
                      f"counted as normal: {', '.join(sorted(no_finish, key=_sort_key))}")
        unknown = sorted((n for n in numbers if n not in listed), key=_sort_key)
        spares, official = [], (detail.get("cardCount") or {}).get("official")
        for (number, finish), got in copies.get((set_name, language), {}).items():
            n = min(got["raw"], got["raw"] + got["graded"] - 1)
            if n > 0 and number in listed:
                spares.append({**listed[number], "spares": n, "paid": got["paid"],
                               "finish": finish if got["finish"] else None,
                               "finish_name": got["finish"],
                               "base": bool(official and number.isdigit()
                                            and int(number) <= official)})
        spares.sort(key=lambda c: (_sort_key(normalize_number(c.get("localId"))),
                                   c.get("finish") or ""))
        results.append({
            "set_name": set_name, "language": language, "set_id": set_id,
            "tcgdex_lang": lang_used, "total": len(listed),
            "owned_count": len(numbers) - len(unknown),
            "missing": missing, "prints": by_print, "unknown_owned": unknown,
            "card_keys": keys, "series": series_name(detail, lang_used),
            "released": detail.get("releaseDate") or "",
            "spares": spares, "source": source,
            # For the binder page (see binder_data).
            "cards": sorted(listed.values(),
                            key=lambda c: _sort_key(normalize_number(c.get("localId")))),
            "owned_numbers": set(numbers), "official": official,
            "variants": prints, "owned_finishes": owned_finishes, "logo": detail.get("logo"),
        })
    return results, unmatched


def completion(r):
    """Percentage of the set's cards owned (0-100)."""
    return 100.0 * r["owned_count"] / r["total"] if r["total"] else 0.0


def apply_threshold(results, min_complete):
    """Split results into (kept, below): only sets at least `min_complete`
    percent complete are worth hunting the rest of."""
    kept = [r for r in results if completion(r) >= min_complete]
    below = [r for r in results if completion(r) < min_complete]
    return kept, below


def prune_ordered(results, path, arrived_path=None):
    """Move cards on order (ordered.txt) that are now in the collection out to
    the arrived file, judged against every set just checked -- before the
    --min-complete cut, so a card from a barely started set still counts. A
    card in two checked collections of one set (an English and a German one,
    say) only counts as arrived once neither is missing it."""
    checked = {key for r in results for key in r.get("card_keys", ())}
    missing = {card_key(c["id"], c.get("finish")) for r in results
               for c in r.get("prints", r["missing"]) if c.get("id")}
    arrived, names = prune_arrived(path, checked, missing, arrived_path)
    if arrived:
        print(f"\n{len(arrived)} ordered card(s) now in the collection, moved from "
              f"{path} to {arrived_path or default_arrived_path(path)}:")
        for line in arrived:
            print(f"  {line}")
    if names:
        print(f"\n{names} line(s) in {path} name a card rather than a TCGdex card id, so "
              "can't be checked against the collection: take them out by hand once they arrive.")


def print_report(results, unmatched, below=(), min_complete=0):
    print("\n" + "=" * 60)
    for r in results:
        print(f"\n{r['set_name']} [{r['set_id']}, {r['language']}]: own "
              f"{r['owned_count']}/{r['total']} ({completion(r):.0f}%), "
              f"missing {len(r['missing'])}")
        for c in r["missing"]:
            name, name_en = c.get("name", ""), c.get("name_en")
            shown = f"{name} ({name_en})" if name_en and name_en != name else name
            print(f"  #{c.get('localId', '?'):<8} {shown}")
        if r["unknown_owned"]:
            print(f"  (owned but not in TCGdex's list: {', '.join(r['unknown_owned'])} -- "
                  "numbering mismatch or wrong set match)")
    if below:
        shown = ", ".join(f"{r['set_name']} ({completion(r):.0f}%)" for r in below)
        print(f"\nLeft out {len(below)} set(s) under {min_complete:g}% complete: {shown}")
    if unmatched:
        print("\nCouldn't check these sets -- add them to set_map.json "
              "(or pass --map \"Set Name=CODE\"):")
        for set_name, language, reason in unmatched:
            print(f"  {set_name} ({language}): {reason}")
    total_missing = sum(len(r["missing"]) for r in results)
    print(f"\n{total_missing} missing card(s) across {len(results)} set(s).")
    for r in results:
        extra = sum(1 for c in r.get("prints", ()) if c.get("finish"))
        if extra:
            print(f"{r['set_name']}: {extra} print(s) of cards with reverse holos missing "
                  "for the wants list (missing_prints.csv).")


def write_csv(results, path):
    # utf-8-sig (with a BOM) so Excel on Windows reads Japanese card names
    # correctly instead of showing them as mojibake.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(OUT_COLUMNS)
        for r in results:
            for c in r["missing"]:
                w.writerow([r["set_name"], r["set_id"], r["language"],
                            c.get("localId", ""), c.get("name", ""), c.get("id", ""),
                            c.get("name_en") or ""])


def write_prints_csv(results, path):
    """missing_cards.csv's rows print by print, for wants_list.py: the same
    columns plus Finish, with each print not owned of cards whose finishes
    were checked (see find_missing) and the plain missing cards of every
    other set."""
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow([*OUT_COLUMNS, "Finish"])
        for r in results:
            for c in r.get("prints", r["missing"]):
                w.writerow([r["set_name"], r["set_id"], r["language"],
                            c.get("localId", ""), c.get("name", ""), c.get("id", ""),
                            c.get("name_en") or "", c.get("finish_name") or ""])


def write_spares_csv(results, path):
    """The cards owned more than once (see find_missing), for trading or
    selling: missing_cards.csv's columns, so price_search.py can read it the
    same way, plus the finish (when the export gives it), how many copies
    are spare, the export's purchase price and whether the card is in the
    set's base (numbered within its printed count) rather than a secret
    rare, its pictures (see card_images) and its rarity (see add_rarities;
    blank if not known). Every spare is listed: spares.html sets aside
    base cards that aren't worth anything as bulk (see spares_page.py).
    Returns the copies written."""
    copies = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(SPARES_COLUMNS)
        for r in results:
            for c in r.get("spares", ()):
                w.writerow([r["set_name"], r["set_id"], r["language"],
                            c.get("localId", ""), c.get("name", ""), c.get("id", ""),
                            c.get("name_en") or "", c.get("finish_name") or "",
                            c["spares"], c.get("paid") or "", "yes" if c.get("base") else "",
                            *(url or "" for url in card_images(r, c)), c.get("rarity") or ""])
                copies += c["spares"]
    return copies


def write_binder_cards_csv(results, path):
    """Every card of the sets in `results` (the binder page's), in
    missing_cards.csv's columns, for price_search.py to price with PulseAPI
    into binder_prices.csv for the page. Returns the cards written."""
    n = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(OUT_COLUMNS)
        for r in results:
            for c in r.get("cards", ()):
                w.writerow([r["set_name"], r["set_id"], r["language"], c.get("localId", ""),
                            c.get("name", ""), c.get("id", ""), c.get("name_en") or ""])
                n += 1
    return n


# (set id, Japanese release date) for Japanese sets whose name find_missing
# can't match to a Japanese list, for the distribution page's order. Dates
# are TCGdex's, except for the three with no id, which it doesn't have
# (Bulbapedia's).
JA_RELEASES = {
    "Thunder Knuckle": ("BW8b", "2012-12-14"),
    "Bonds to the End of Time": ("", "2008-12-26"),
    "Moonlit Pursuit": ("", "2007-10-26"),
    "Diamond & Pearl Promos": ("", "2006-12-01"),
}


def set_release(set_name, language, set_map):
    """(set id, release date) for a set find_missing couldn't check: from JA_RELEASES, or whichever TCGdex
    dataset has the set. Blank where not known."""
    if language.lower() == "japanese" and set_name in JA_RELEASES:
        return JA_RELEASES[set_name]
    set_id = resolve_set_id(set_name, language, set_map)
    if not set_id:
        return "", ""
    own = tcgdex_langs_for(language)
    for lang in (*own, *(x for x in TCGDEX_LANGS if x not in own)):
        detail = binder_cover._fetch_json(f"{TCGDEX_BASE}/{lang}/sets/{set_id}")
        if detail:
            return set_id, detail.get("releaseDate") or ""
    return set_id, ""


def read_cards(csv_path, language_of=None):
    """Every card in the export, also those read_owned can't match to a set
    list: {(set_name, language): {number, or name if it has none: [rarity
    code or "", copies, name]}}. Sealed products, which have neither a number nor
    a rarity, are left out; so do some Energy cards, which aren't. `language_of`
    is as for read_owned."""
    sets = {}
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            set_name = (row.get("Set Name") or "").strip()
            name = (row.get("Product Name") or "").strip()
            rarity = (row.get("Rarity") or "").strip()
            number = normalize_number(row.get("Card Number")) or basic_energy_number(name)
            if not set_name or not (number or rarity or name.lower().endswith(" energy")):
                continue
            try:
                quantity = int(float(row.get("Quantity") or 1))
            except ValueError:
                quantity = 1
            if quantity <= 0:
                continue
            language = (row.get("Language") or "").strip() or "English"
            if language_of:
                language = language_of(set_name, language)
            card = sets.setdefault((set_name, language), {}).setdefault(number or name, ["", 0, name])
            card[0] = card[0] or rarity
            card[1] += quantity
    return sets


def language_fixer(set_map):
    """A function giving the language to file a card under from its (set
    name, language) in the export: English for a Japanese one from a set that
    only came out in English. RareCandyExporter takes a card's language from
    its picture, and calls it Japanese if it can't tell."""
    known = {}

    def fix(set_name, language):
        key = (set_name, language)
        if key not in known:
            english = (language.lower() == "japanese" and set_name not in JA_RELEASES
                       and not mapped_code(set_map, set_name, language)
                       and not _exact_match(set_name, "name", ("ja",))
                       and _exact_match(set_name, "name", ("en",)))
            known[key] = "English" if english else language
        return known[key]
    return fix


RARITY_SETS_DAYS = 7  # how long set_rarities' answers are kept


def set_rarities(path):
    """Write {"at": time, "ja": {set id: [rarity, ...]}, "en": ...} to
    `path`: every rarity TCGdex gives any card of each set, so the
    distribution page can tell one a set doesn't have from one with none
    owned. It's one request per rarity, for every set at once, and only done
    again after RARITY_SETS_DAYS."""
    try:
        with open(path, encoding="utf-8") as f:
            if time.time() - json.load(f)["at"] < RARITY_SETS_DAYS * 86400:
                return
    except (OSError, ValueError, KeyError):
        pass
    todo = [(lang, name) for lang in ("ja", "en")
            for name in binder_cover._fetch_json(f"{TCGDEX_BASE}/{lang}/rarities") or ()]

    def fetch(key):
        return key, binder_cover._fetch_json(
            f"{TCGDEX_BASE}/{key[0]}/cards?rarity=eq:{urllib.parse.quote(key[1])}")

    found = {"ja": {}, "en": {}}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for (lang, name), cards in pool.map(fetch, todo):
            if cards is None:
                print("[rarity] TCGdex couldn't list every rarity's cards, so which rarities each "
                      "set has will be tried again next run.")
                return
            for c in cards:
                names = found[lang].setdefault(c["id"].rsplit("-", 1)[0], [])
                if name not in names:
                    names.append(name)
    if todo:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"at": time.time(), **found}, f, indent=0, sort_keys=True)


def write_distribution_csv(cards, results, set_map, path, cards_path=None):
    """How many of `cards` (see read_cards) are owned from each set at each
    rarity, for the distribution page: RareCandy's rarity, or TCGdex's where
    it gives none (see add_rarities). `cards_path` gets every card counted,
    in missing_cards.csv's columns plus its rarity, copies and picture, for
    the page's pictures and for price_search.py. Returns the sets written."""
    listed = []
    checked = {(r["set_name"], r["language"]): r for r in results}
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(DISTRIBUTION_COLUMNS)
        for (set_name, language), owned in sorted(cards.items()):
            r, names, known = checked.get((set_name, language)), {}, {}
            if r:
                set_id, released = r["set_id"], r["released"]
                known = {normalize_number(c.get("localId")): c for c in r["cards"]}
                names = {number: c.get("rarity") for number, c in known.items()}
            else:
                set_id, released = set_release(set_name, language, set_map)
            counts = {}
            for number, (code, copies, name) in owned.items():
                column = rarity_column(code, names.get(number), language.lower() == "japanese",
                                       set_id)
                got = counts.setdefault(column, [0, 0])
                got[0] += 1
                got[1] += copies
                c = known.get(number, {})
                picture = card_images(r, c)[0] if c else None
                if not picture and set_id and language.lower() == "japanese" and number != name:
                    picture = f"{SCRYDEX_IMAGES}/{set_id.lower()}_ja-{number.lower()}/medium"
                listed.append([set_name, set_id, language, c.get("localId") or number,
                               c.get("name") or name, c.get("id") or "", name, column, copies,
                               picture or ""])
            for column, (n, copies) in sorted(counts.items()):
                w.writerow([set_name, set_id, language, released, column, n, copies])
    if cards_path:
        with open(cards_path, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows([[*OUT_COLUMNS, "Rarity", "Copies", "Picture"], *listed])
    return len(cards)


def write_json(results, unmatched, path, below=(), min_complete=0):
    """Machine-readable version of the report, grouped by set, for downstream
    tools (e.g. marketplace search). Rarity is TCGdex's (see add_rarities),
    null where it isn't known or wasn't looked up; finish isn't known here,
    so it's always null."""
    sets = []
    for r in results:
        sets.append({
            "set_id": r["set_id"],
            "set_name": r["set_name"],
            "language": r["language"],
            "tcgdex_lang": r["tcgdex_lang"],
            "total": r["total"],
            "owned": r["owned_count"],
            "percent_complete": round(completion(r), 1),
            "missing": [{
                "card_id": c.get("id"),
                "set_id": r["set_id"],
                "set_name": r["set_name"],
                "local_id": c.get("localId"),
                "name": c.get("name"),
                "name_en": c.get("name_en"),
                "language": r["language"],
                "tcgdex_lang": r["tcgdex_lang"],
                "rarity": c.get("rarity"),
                "finish": None,
            } for c in r["missing"]],
        })
    data = {
        "min_complete": min_complete,
        "sets": sets,
        "below_threshold": [{
            "set_id": r["set_id"], "set_name": r["set_name"], "language": r["language"],
            "total": r["total"], "owned": r["owned_count"],
            "percent_complete": round(completion(r), 1),
        } for r in below],
        "unmatched": [{"set_name": n, "language": lang, "reason": why}
                      for n, lang, why in unmatched],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def card_images(r, c):
    """(small, large) picture URLs for a missing card, or (None, None):
    TCGdex's own where it has one, else scrydex's for Japanese cards."""
    if c.get("image"):
        return f"{c['image']}/low.webp", f"{c['image']}/high.webp"
    if r["tcgdex_lang"] == "ja" and c.get("localId"):
        base = (f"{SCRYDEX_IMAGES}/{r['set_id'].lower()}_ja-"
                f"{normalize_number(c['localId']).lower()}")
        return f"{base}/medium", f"{base}/large"
    return None, None


def set_logo(r):
    """The set's logo picture URL, or None: scrydex's for a Japanese set
    (TCGdex has none for them), else TCGdex's."""
    if r.get("tcgdex_lang") == "ja":
        return f"{SCRYDEX_IMAGES}/{r['set_id'].lower()}_ja-logo/logo"
    return f"{r['logo']}.webp" if r.get("logo") else None


def _picture_base(r, c):
    """(base URL, index into binder_page.PICTURE_SUFFIXES) for a card's
    pictures, as card_images makes them, or (None, 0)."""
    small, _ = card_images(r, c)
    if not small:
        return None, 0
    for i, (suffix, _) in enumerate(PICTURE_SUFFIXES):
        if suffix and small.endswith(suffix):
            return small[: -len(suffix)], i
    return None, 0


def _is_ex(c):
    """An ex card ("Pikachu ex", "ピカチュウex", "メガリザードンXex"), but not
    a name that only ends in the letters ("Pokédex")."""
    return bool(re.search(r"(?:^|[^a-z])ex$", (c.get("name") or "").strip()))


# Rarities whose cards aren't holo: RareCandy's codes and TCGdex's names.
NOT_HOLO = {"c", "u", "common", "uncommon", "none"}


def is_holo(c, rarity, past_printed, variant=None):
    """Whether a card (or its `variant` print) is holo, for the binder
    page's sparkle: every reverse holo and card numbered past the set's
    printed count; otherwise by its rarity (the export's code, or TCGdex's
    name), anything above uncommon, and with no rarity known, ex cards."""
    if variant or past_printed:
        return True
    if rarity:
        return rarity.strip().lower() not in NOT_HOLO
    return _is_ex(c)


def binder_data(results, ordered=None, rarities=None, reverse_pictures=None):
    """Every set in `results` for binder_page.write_binder_html: a dict per
    binder with key (for the page's address), name, code, lang, series,
    released and cards, a dict per pocket in binder order. A card's keys are
    kept short, as there are thousands: n (number), a (name), e (English
    name, if known and different), o (1 if owned), x (spare copies), d
    (its TCGdex id, which its price is under), r
    (shops it's on order from, [] if no shop was noted), s (1 if numbered
    past the set's printed count: a secret rare), v (the reverse holo it
    is), h (1 if it's holo, see is_holo; `rarities` is read_owned's), i
    and k (picture base URL and suffix pair, see _picture_base), b
    (1 if it starts a new page, the pockets before it left empty).

    A reverse holo gets PulseAPI's own picture of that print, and its name
    for the pattern, from `reverse_pictures` (card_prices.cache_reverse_pictures)
    where it's there; otherwise the normal print's picture.

    Each set is in number order. A set whose export says each copy's
    finish (MEGA Dream ex) gets a second binder too, "with variants", laid
    out as that binder is: the main numbering's cards that aren't ex, each
    followed by its reverse holos, then the main numbering's ex cards from
    the top of a new page, then everything numbered past it (ARs and up)."""
    ordered, rarities = ordered or {}, rarities or {}
    reverse_pictures = reverse_pictures or {}
    out = []
    for r in results:
        if not r.get("cards"):
            continue
        export_rarity = rarities.get((r["set_name"], r["language"]), {})
        lang = LANGUAGE_CODES.get(r["language"].lower(), r["language"][:2].upper())
        official = r.get("official")
        spares, spares_by_print = {}, {}
        for c in r.get("spares", ()):
            number = normalize_number(c.get("localId"))
            spares[number] = spares.get(number, 0) + c["spares"]
            key = (number, c.get("finish") or FINISH_NORMAL)
            spares_by_print[key] = spares_by_print.get(key, 0) + c["spares"]

        def pocket(c, owned, shops, extra, variant=None, picture=None):
            number = normalize_number(c.get("localId"))
            base, kind = picture or _picture_base(r, c)
            name_en = c.get("name_en")
            d = {"n": c.get("localId") or number, "a": c.get("name") or ""}
            if name_en and name_en != d["a"]:
                d["e"] = name_en
            if owned:
                d["o"] = 1
                if extra:
                    d["x"] = extra
            elif shops is not None:
                d["r"] = shops
            if c.get("id"):
                d["d"] = c["id"]  # for its price (see card_prices)
            past = bool(official and not (number.isdigit() and int(number) <= official))
            if past:
                d["s"] = 1
            if variant:
                d["v"] = variant
            if is_holo(c, export_rarity.get(number) or c.get("rarity"), past, variant):
                d["h"] = 1
            if base:
                d["i"] = base
                if kind:
                    d["k"] = kind
            return d

        meta = {"code": r["set_id"], "lang": lang, "series": r.get("series") or "Other",
                "released": r.get("released") or "", "logo": set_logo(r)}
        owned = r.get("owned_numbers") or set()
        out.append({**meta, "key": f'{r["set_id"]}-{r["language"]}', "name": r["set_name"],
                    "cards": [pocket(c, normalize_number(c.get("localId")) in owned,
                                     _ordered_from(c, ordered),
                                     spares.get(normalize_number(c.get("localId")), 0))
                              for c in r["cards"]]})
        if not r.get("variants"):
            continue
        photos = reverse_pictures.get(f'{r["set_id"]}|{r["language"]}', {})
        main, exes, past = [], [], []
        for c in r["cards"]:
            number = normalize_number(c.get("localId"))
            got = set(r["owned_finishes"].get(number, ()))
            if None in got:  # owned, finish not given: counted as normal
                got = (got - {None}) | {FINISH_NORMAL}
            prints = r["variants"].get(c.get("id")) or [(FINISH_NORMAL, "Normal", None)]
            if not got and number in owned:
                got = {FINISH_NORMAL}
            pockets = []
            for key, name, _ in prints:
                shops = ordered.get(card_key(c.get("id"), key))
                picture = None
                if key != FINISH_NORMAL and f"{number} {key}" in photos:
                    url, name = photos[f"{number} {key}"]
                    name = re.sub("^Rocket", "Team Rocket", name)
                    picture = url, WHOLE_PICTURE
                pockets.append(pocket(c, key in got, shops, spares_by_print.get((number, key), 0),
                                      None if key == FINISH_NORMAL else
                                      name.replace(" Reverse Holo", " reverse"), picture))
            if official and not (number.isdigit() and int(number) <= official):
                past += pockets
            elif _is_ex(c):
                exes += pockets
            else:
                main += pockets
        if exes:
            exes[0] = {**exes[0], "b": 1}  # the ex cards start a page of their own
        out.append({**meta, "key": f'{r["set_id"]}-{r["language"]}-variants',
                    "name": f'{r["set_name"]} (with variants)', "cards": main + exes + past})
    return out


HTML_STYLE = """
:root {
  --bg: #f4f3ef; --panel: #ffffff; --text: #1c1c1e; --muted: #6e6e73; --line: #e4e2dc;
  --track: #ebe9e3; --shadow: 0 1px 2px rgba(20, 20, 30, .06), 0 4px 14px rgba(20, 20, 30, .06);
  --lift: 0 2px 4px rgba(20, 20, 30, .08), 0 12px 28px rgba(20, 20, 30, .12);
  --t0: #d1495b; --t1: #df7a22; --t2: #c79a00; --t3: #6a9f1e; --t4: #1f9d63; --t5: #7c5cff;
  --ord: #d9741a;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #111113; --panel: #1b1b1e; --text: #f2f2f4; --muted: #9d9da6; --line: #2c2c31;
    --track: #2a2a2f; --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 4px 14px rgba(0, 0, 0, .25);
    --lift: 0 2px 4px rgba(0, 0, 0, .5), 0 14px 30px rgba(0, 0, 0, .45);
    --t0: #f07a8a; --t1: #f5a050; --t2: #e8c547; --t3: #9fd04a; --t4: #3fcf8e; --t5: #a58bff;
    --ord: #f5a050;
  }
}
.t0 { --tier: var(--t0); } .t1 { --tier: var(--t1); } .t2 { --tier: var(--t2); }
.t3 { --tier: var(--t3); } .t4 { --tier: var(--t4); } .t5 { --tier: var(--t5); }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--text); -webkit-font-smoothing: antialiased;
       font: 15px/1.45 system-ui, -apple-system, "Segoe UI", "Hiragino Sans", "Yu Gothic", sans-serif; }
main { max-width: 1180px; margin: 0 auto; padding: 36px 16px 64px; }
header.top { display: flex; flex-wrap: wrap; gap: 24px; align-items: center; margin-bottom: 24px; }
header.top .intro { flex: 1 1 260px; }
h1 { font-size: 32px; letter-spacing: -0.02em; margin: 0 0 4px; }
.sub { color: var(--muted); margin: 0; }
.stats { display: flex; flex-wrap: wrap; gap: 10px; }
.stat { background: var(--panel); border-radius: 14px; padding: 12px 16px; box-shadow: var(--shadow);
        min-width: 120px; }
.stat b { display: block; font-size: 24px; letter-spacing: -0.01em; font-variant-numeric: tabular-nums; }
.stat span { color: var(--muted); font-size: 13px; }
.stat.overall b { color: var(--tier); }
.stat.ordered b { color: var(--ord); }
.controls { display: flex; flex-wrap: wrap; gap: 12px 22px; align-items: center; margin-bottom: 8px;
            padding: 10px 14px; background: var(--panel); border-radius: 14px; box-shadow: var(--shadow); }
.switch { display: inline-flex; gap: 10px; align-items: center; cursor: pointer; user-select: none; }
.switch input { position: absolute; opacity: 0; pointer-events: none; }
.switch i { width: 38px; height: 22px; border-radius: 11px; background: var(--track); position: relative;
            transition: background .2s; flex: none; }
.switch i::after { content: ""; position: absolute; top: 3px; left: 3px; width: 16px; height: 16px;
                   border-radius: 50%; background: #fff; box-shadow: 0 1px 3px rgba(0, 0, 0, .3);
                   transition: transform .2s; }
.switch input:checked + i { background: var(--t4); }
.switch input:checked + i::after { transform: translateX(16px); }
.switch input:focus-visible + i { outline: 2px solid var(--t4); outline-offset: 2px; }
.controls select { font: inherit; padding: 5px 10px; border-radius: 8px; border: 1px solid var(--line);
                   background: var(--bg); color: var(--text); cursor: pointer; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-left: auto; color: var(--muted);
          font-size: 13px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend span::before { content: ""; width: 10px; height: 10px; border-radius: 50%; background: var(--tier); }
section { margin-top: 40px; }
h2 { font-size: 24px; letter-spacing: -0.01em; margin: 0; }
.lang-sub { color: var(--muted); margin: 2px 0 16px; }
h3 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted);
     margin: 26px 0 12px; font-weight: 650; display: flex; align-items: center; gap: 10px; }
h3::after { content: ""; flex: 1; height: 1px; background: var(--line); }
h3 span { font-weight: 500; text-transform: none; letter-spacing: 0; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(232px, 1fr)); gap: 12px; }
.tile { font: inherit; color: inherit; text-align: left; width: 100%;
        display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 14px; align-items: center;
        padding: 14px; border-radius: 16px; border: 1px solid color-mix(in srgb, var(--tier) 22%, var(--line));
        background: linear-gradient(150deg, color-mix(in srgb, var(--tier) 13%, var(--panel)), var(--panel) 65%);
        box-shadow: var(--shadow); transition: transform .15s ease, box-shadow .15s ease, border-color .15s; }
button.tile { cursor: pointer; }
button.tile:hover { transform: translateY(-2px); box-shadow: var(--lift); }
button.tile:focus-visible { outline: 2px solid var(--tier); outline-offset: 2px; }
.tile[aria-expanded="true"] { border-color: var(--tier);
        box-shadow: 0 0 0 3px color-mix(in srgb, var(--tier) 30%, transparent), var(--lift); }
.ring { position: relative; width: 68px; height: 68px; grid-row: span 3; }
.ring svg { width: 100%; height: 100%; transform: rotate(-90deg); display: block; }
.ring circle { fill: none; stroke-width: 7; }
.ring .bg { stroke: var(--track); }
.ring .fg { stroke: var(--tier); stroke-linecap: round; }
.ring b { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
          font-size: 19px;
          letter-spacing: -0.03em; font-variant-numeric: tabular-nums; }
.ring b small { font-size: 12px; font-weight: 600; margin-left: 1px; }
.tname { font-weight: 650; line-height: 1.25; overflow-wrap: anywhere; align-self: end; }
.meta { color: var(--muted); font-size: 13px; font-variant-numeric: tabular-nums; }
.chips { display: flex; flex-wrap: wrap; gap: 4px; justify-self: start; align-self: start; }
.chips .chip { padding: 2px 7px; font-size: 11.5px; }
.chip.ord { color: var(--ord); background: color-mix(in srgb, var(--ord) 14%, transparent); }
.chip { justify-self: start; align-self: start; font-size: 12px; font-weight: 600; padding: 2px 9px;
        border-radius: 999px; color: var(--tier); background: color-mix(in srgb, var(--tier) 14%, transparent); }
.hint { color: var(--muted); font-size: 14px; margin: 14px 2px 0; }
section.has-open .hint { display: none; }
.panel { margin-top: 16px; background: var(--panel); border-radius: 18px;
         box-shadow: var(--lift); border-top: 4px solid var(--tier); overflow: hidden;
         animation: rise .2s ease; }
@keyframes rise { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
.panel[hidden] { display: none; }
.phead { display: flex; align-items: center; gap: 14px; padding: 16px 18px;
         border-bottom: 1px solid var(--line);
         background: linear-gradient(90deg, color-mix(in srgb, var(--tier) 10%, var(--panel)), var(--panel)); }
.phead .ring { width: 56px; height: 56px; }
.phead .ring b { font-size: 15px; }
.phead div { flex: 1; min-width: 0; }
.phead h4 { margin: 0; font-size: 19px; letter-spacing: -0.01em; }
.phead p { margin: 0; color: var(--muted); font-size: 14px; }
.close { font: inherit; font-size: 22px; line-height: 1; width: 36px; height: 36px; border-radius: 50%;
         border: 0; background: transparent; color: var(--muted); cursor: pointer; flex: none; }
.close:hover { background: var(--track); color: var(--text); }
.cards { list-style: none; margin: 0; padding: 14px 18px 18px; display: grid; gap: 4px 20px;
         grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); }
.card { display: flex; gap: 8px; align-items: baseline; min-width: 0; padding: 3px 0; }
.card .num { color: var(--muted); font-variant-numeric: tabular-nums; min-width: 3.6em; font-size: 13px; }
.card .en { color: var(--muted); }
.gem { flex: none; align-self: center; display: inline-flex; align-items: center; gap: 6px;
       padding: 2px 9px 2px 8px; border-radius: 999px; background: var(--ord); color: var(--bg);
       font-size: 12px; font-weight: 700; letter-spacing: .02em; line-height: 1.4; cursor: help;
       box-shadow: 0 0 0 3px color-mix(in srgb, var(--ord) 22%, transparent); }
.gem::before { content: ""; width: 8px; height: 8px; border-radius: 2px; transform: rotate(45deg);
               background: var(--bg); }
.card.ordered .cname { color: var(--ord); font-weight: 650; }
.legend .ord::before { width: 8px; height: 8px; margin: 0 1px; border-radius: 2px; transform: rotate(45deg);
                       background: var(--ord); }
.pics .card { position: relative; }
.pics .card .gem { position: absolute; top: 8px; right: 8px; font-size: 13px; padding: 3px 10px 3px 9px;
                   box-shadow: 0 0 0 2px #fff, 0 2px 8px rgba(0, 0, 0, .45); }
.pics .card.ordered a.pic { outline: 3px solid var(--ord); outline-offset: -1px; }
.card a.pic { display: none; }
.pics .cards { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 18px 16px; }
.pics .card { flex-direction: column; gap: 1px; font-size: 13px; padding: 0; }
.pics .card a.pic { display: block; width: 100%; aspect-ratio: 63 / 88; border-radius: 8px; margin-bottom: 6px;
                background: var(--track); overflow: hidden; box-shadow: var(--shadow);
                transition: transform .15s ease, box-shadow .15s ease; }
.pics .card a.pic:hover { transform: translateY(-3px) scale(1.02); box-shadow: var(--lift); }
.pics .card img { width: 100%; height: 100%; object-fit: cover; display: block; }
.pics .card img.broken { display: none; }
.pics .card a.pic { position: relative; }
.pics .card .rarity { position: absolute; left: 6px; bottom: 6px;
                      box-shadow: 0 0 0 1.5px rgba(255, 255, 255, .85), 0 1px 4px rgba(0, 0, 0, .4); }
.pics .card .cname { font-weight: 600; }
.card { flex-wrap: wrap; }
.px { flex-basis: 100%; display: flex; flex-wrap: wrap; gap: 0 12px; margin: -3px 0 3px 55px;
      font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.px a, .px span { color: inherit; text-decoration: none; white-space: nowrap; }
.px a:hover b { text-decoration: underline; }
.px i { font-style: normal; margin-right: 4px; }
.px b { color: var(--text); font-weight: 600; }
.px .none { display: none; }
.px .old b { color: var(--muted); font-weight: 500; }
.px .old b::after { content: "*"; }
/* The cheapest listing is a played copy (LP or worse). */
.px .worn b { color: var(--t0); }
.px .worn i::after { content: attr(data-worn); margin-left: 4px; padding: 0 4px; border-radius: 4px;
                     background: var(--t0); color: var(--panel); font-size: 10px; font-weight: 700; }
.pics .card { flex-wrap: nowrap; }
.pics .px { flex-basis: auto; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 4px;
            margin: 5px 0 0; padding-top: 5px; border-top: 1px solid var(--line); }
.pics .px > * { display: flex; flex-direction: column; min-width: 0; line-height: 1.25; }
.pics .px i { font-size: 10px; text-transform: uppercase; letter-spacing: .05em; margin: 0; }
.pics .px b { font-size: 12.5px; overflow: hidden; text-overflow: ellipsis; }
.pics .px .none b { color: var(--muted); font-weight: 400; }
body.noprices .px, body.noprices #prices-asof { display: none; }
a.stat { color: inherit; text-decoration: none; transition: box-shadow .15s ease; }
a.stat:hover { box-shadow: var(--lift); }
details.unmatched { margin-top: 44px; color: var(--muted); }
details.unmatched summary { cursor: pointer; font-weight: 600; }
details.unmatched ul { padding-left: 20px; font-size: 14px; }
@media (max-width: 560px) {
  h1 { font-size: 26px; }
  .grid { grid-template-columns: 1fr 1fr; gap: 10px; }
  .tile { grid-template-columns: 1fr; padding: 12px; }
  .ring { grid-row: auto; width: 64px; height: 64px; }
  .legend { margin-left: 0; }
  .pics .cards { grid-template-columns: repeat(2, 1fr); }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }
"""

HTML_SCRIPT = """
(function () {
  const data = JSON.parse(document.getElementById('card-prices').textContent);
  const cur = {GBP: '£', EUR: '€', USD: '$'}[data.currency] || data.currency + ' ';
  const money = v => cur + v.toLocaleString('en-GB', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const labels = [['pulse', 'Pulse', 'PulseAPI UK market price'],
                  ['cm', 'CM', 'Cardmarket'], ['low', 'Low', 'Cheapest listing online']];
  let any = false;
  document.querySelectorAll('li.card[data-id]').forEach(li => {
    const p = data.cards[li.dataset.id];
    if (!p) return;
    const row = document.createElement('span');
    row.className = 'px';
    for (const [key, label, what] of labels) {
      // Every price gets a slot, so they line up under the pictures.
      const [price, url, hover] = p[key] || [];
      const a = document.createElement(price ? 'a' : 'span');
      if (price) {
        a.href = url; a.target = '_blank'; a.rel = 'noopener';
        a.title = what + (hover ? ' · ' + hover : '');
        if (/last seen/.test(hover || '')) a.className = 'old';
      } else {
        a.className = 'none'; a.title = what + ': not found';
      }
      const i = document.createElement('i'), b = document.createElement('b');
      i.textContent = label; b.textContent = price ? cur + price : '–';
      const worn = key === 'low' && / · (LP|MP|HP|DMG)( · |$)/.exec(hover || '');
      if (worn) { a.className = 'worn'; i.dataset.worn = worn[1]; }
      a.append(i, b);
      row.append(a);
    }
    li.append(row);
    any = true;
  });
  const asof = document.getElementById('prices-asof');
  if (any && data.asof) asof.textContent = ' · prices from ' + data.asof;
  const sw = document.getElementById('prices');
  if (!any) { sw.closest('label').style.display = 'none'; return; }
  const show = on => {
    document.body.classList.toggle('noprices', !on);
    try { localStorage.setItem('noprices', on ? '' : '1'); } catch (e) {}
  };
  sw.addEventListener('change', () => show(sw.checked));
  try { if (localStorage.getItem('noprices')) { sw.checked = false; show(false); } } catch (e) {}
})();
const box = document.getElementById('pics');
function loadPics(root) {
  if (!document.body.classList.contains('pics')) return;
  root.querySelectorAll('img[data-src]').forEach(img => {
    img.src = img.dataset.src; img.removeAttribute('data-src');
  });
}
function showPics(on) {
  document.body.classList.toggle('pics', on);
  document.querySelectorAll('.panel:not([hidden])').forEach(loadPics);
  try { localStorage.setItem('pics', on ? '1' : '0'); } catch (e) {}
}
box.addEventListener('change', () => showPics(box.checked));
// Pictures are on unless they've been turned off here ('' was off before
// they were on by default).
try { const saved = localStorage.getItem('pics'); if (saved === '0' || saved === '') box.checked = false; }
catch (e) {}
showPics(box.checked);
function closeAll(section) {
  section.querySelectorAll('.panel').forEach(p => p.hidden = true);
  section.querySelectorAll('button.tile').forEach(t => t.setAttribute('aria-expanded', 'false'));
  section.classList.remove('has-open');
}
document.querySelectorAll('button.tile').forEach(tile => tile.addEventListener('click', () => {
  const section = tile.closest('section');
  const panel = document.getElementById(tile.dataset.panel);
  const wasOpen = !panel.hidden;
  closeAll(section);
  if (wasOpen) return;
  panel.hidden = false;
  tile.setAttribute('aria-expanded', 'true');
  section.classList.add('has-open');
  loadPics(panel);
  if (panel.getBoundingClientRect().top > innerHeight - 160)
    panel.scrollIntoView({behavior: 'smooth', block: 'start'});
}));
document.querySelectorAll('.close').forEach(b => b.addEventListener('click', () => {
  const section = b.closest('section');
  const tile = section.querySelector('button.tile[aria-expanded="true"]');
  closeAll(section);
  if (tile) tile.focus({preventScroll: true});
}));
document.getElementById('sort').addEventListener('change', e => {
  const by = e.target.value;
  const natural = (x, y) => x.localeCompare(y, undefined, {numeric: true, sensitivity: 'base'});
  document.querySelectorAll('.sets').forEach(list => [...list.children].sort((a, b) => by === 'name'
      ? natural(a.dataset.name, b.dataset.name)
      : by === 'code' ? natural(a.dataset.code, b.dataset.code)
      : by === 'missing' ? a.dataset.missing - b.dataset.missing || b.dataset.pct - a.dataset.pct
      : b.dataset.pct - a.dataset.pct || a.dataset.missing - b.dataset.missing)
    .forEach(el => list.appendChild(el)));
});
"""

# Completion colours: (lowest percentage, label), most complete first; a set
# takes the first one it reaches. Their classes are t5 down to t0.
TIERS = [(100, "Complete"), (90, "90%+"), (80, "80%+"), (70, "70%+"), (50, "50%+"), (0, "Under 50%")]


def _tier(pct):
    """CSS class for a completion percentage's colour (see TIERS)."""
    return next(f"t{len(TIERS) - 1 - i}" for i, (low, _) in enumerate(TIERS) if pct >= low)


def _ring(pct):
    """A completion ring with the percentage in the middle, rounded down so
    a set is only shown at 100% (or 90%) once it's there."""
    length = 2 * 3.14159 * 28 * pct / 100
    return (f'<span class="ring"><svg viewBox="0 0 64 64" aria-hidden="true">'
            f'<circle class="bg" cx="32" cy="32" r="28"/>'
            f'<circle class="fg" cx="32" cy="32" r="28" stroke-dasharray="{length:.1f} 999"/>'
            f'</svg><b>{int(pct)}<small>%</small></b></span>')


def _ordered_from(c, ordered):
    """The shops a missing card was ordered from (see read_ordered_shops),
    any print of it, or None if it isn't on order."""
    key = card_key(c.get("id"))
    if not key:
        return None
    hits = [shops for k, shops in ordered.items() if k == key or k.startswith(key + " ")]
    return [s for shops in hits for s in shops] if hits else None


def _set_tile(r, panel_id, ordered=None):
    """A set's tile: completion ring, name and missing count, and how many of
    those are on order. Clicking it opens the panel `panel_id` with its
    missing cards; a complete set's tile has nothing to open."""
    e = html.escape
    pct, missing = completion(r), len(r["missing"])
    on_order = sum(_ordered_from(c, ordered or {}) is not None for c in r["missing"])
    ord_chip = f'<span class="chip ord">{on_order} ordered</span>' if on_order else ""
    inner = (f'{_ring(pct)}<span class="tname">{e(r["set_name"])}</span>'
             f'<span class="meta">{e(r["set_id"])} · {r["owned_count"]}/{r["total"]} owned</span>'
             f'<span class="chips"><span class="chip">{f"{missing} missing" if missing else "Complete"}</span>'
             f'{ord_chip}</span>')
    data = (f'data-name="{e(r["set_name"].lower())}" data-code="{e(r["set_id"])}" '
            f'data-pct="{pct:.2f}" '
            f'data-missing="{missing}"')
    if not missing:
        return f'<div class="tile {_tier(pct)}" {data}>{inner}</div>'
    return (f'<button type="button" class="tile {_tier(pct)}" {data} data-panel="{panel_id}" '
            f'aria-expanded="false" aria-controls="{panel_id}">{inner}</button>')


def _set_panel(r, panel_id, ordered=None):
    """A set's missing cards, hidden until its tile is clicked. Cards on
    order (any print of them, in `ordered`; see read_ordered_shops) get an
    "Ordered" gem badge saying where they were ordered from when hovered."""
    e = html.escape
    cards, on_order = [], 0
    for c in r["missing"]:
        name, name_en = c.get("name") or "", c.get("name_en")
        small, large = card_images(r, c)
        badge = rarity_badge(c.get("rarity"), r["tcgdex_lang"], r["set_id"],
                              c.get("localId") or "")
        pic = (f'<a class="pic" href="{e(large)}" target="_blank" rel="noopener">'
               f'<img data-src="{e(small)}" alt="" loading="lazy" '
               f'onerror="this.className=\'broken\'">{badge}</a>' if small
               else f'<a class="pic">{badge}</a>')
        en = f'<span class="en">{e(name_en)}</span>' if name_en and name_en != name else ""
        shops = _ordered_from(c, ordered or {})
        cls, gem = "card", ""
        if shops is not None:
            on_order += 1
            title = f"Ordered from {', '.join(shops)}" if shops else "Ordered"
            cls, gem = "card ordered", f'<span class="gem" title="{e(title)}">Ordered</span>'
        cards.append(f'<li class="{cls}" data-id="{e(c.get("id") or "")}">{pic}<span class="num">#{e(c.get("localId") or "?")}'
                     f'</span><span class="cname">{e(name)}</span>{en}{gem}</li>')
    pct = completion(r)
    return (f'<div class="panel {_tier(pct)}" id="{panel_id}" hidden>'
            f'<div class="phead">{_ring(pct)}<div><h4>{e(r["set_name"])}</h4>'
            f'<p>{e(r["set_id"])} · {e(r["language"])} · {r["owned_count"]}/{r["total"]} owned · '
            f'{len(r["missing"])} missing{f" · {on_order} ordered" if on_order else ""}</p></div>'
            f'<button type="button" class="close" aria-label="Close">×</button></div>'
            f'<ul class="cards">{"".join(cards)}</ul></div>')


def _set_group(sets, prefix, ordered=None):
    """A grid of set tiles, closest to finished first, with their panels
    below it."""
    sets = sorted(sets, key=lambda r: (-completion(r), len(r["missing"]), r["set_name"].lower()))
    ids = [f"{prefix}-{i}" for i in range(len(sets))]
    tiles = "".join(_set_tile(r, i, ordered) for r, i in zip(sets, ids))
    panels = "".join(_set_panel(r, i, ordered) for r, i in zip(sets, ids) if r["missing"])
    return f'<div class="sets grid">{tiles}</div>{panels}'


# Sets left off the overview however complete they are: Mega Evolution promos,
# Japanese and English, which aren't being collected as a set.
HTML_HIDDEN_SETS = ("M-P", "mep")


def on_overview(r, hide_below, hide_sets=()):
    """True if a set belongs on the overview page: complete enough, and not
    one of the set ids in `hide_sets`."""
    return completion(r) >= hide_below and r["set_id"].lower() not in {s.lower() for s in hide_sets}


def write_html(results, unmatched, path, below=(), min_complete=0, hide_below=10, ordered=None,
               prices=None, hide_sets=()):
    """A page to look over: a section per language, the one you own the most
    cards in first, split by series, newest first, with a tile per set
    coloured by how complete it is and saying how many cards it's missing,
    closest to finished first. Clicking a tile shows its missing cards under
    that series' tiles, one set per language at a time. Sets under
    `hide_below` percent complete, and those in `hide_sets` (set ids), are
    left out, and so is a series or
    language with none at or above it, and out of every total. Card pictures are on unless "Show
    card pictures" is unticked, and only the open set's are loaded. Missing
    cards on order (`ordered`, from read_ordered_shops) are marked with a gem.
    Each missing card shows the prices in `prices` (see card_prices), which
    price_search.py refreshes after each search. Cards owned more than once
    (every set's "spares", whatever its completion) are on their own page,
    spares.html (see spares_page.py), which a "spares" tile links to."""
    e = html.escape
    shown = [r for r in [*results, *below] if on_overview(r, hide_below, hide_sets)]
    hidden = {}
    for r in [*results, *below]:
        if completion(r) < hide_below:
            hidden[r["language"]] = hidden.get(r["language"], 0) + 1
    languages = {}
    for r in shown:
        languages.setdefault(r["language"], []).append(r)

    owned = sum(r["owned_count"] for r in shown)
    total = sum(r["total"] for r in shown)
    missing = sum(len(r["missing"]) for r in shown)
    overall = 100.0 * owned / total if total else 0
    # The language you own the most cards in first, as the sections are.
    language_order = sorted(languages.items(),
                            key=lambda kv: (-sum(r["owned_count"] for r in kv[1]), kv[0]))
    # A "cards missing" tile per language, or one tile if there's only one.
    missing_tiles = [(sum(len(r["missing"]) for r in sets), f"{language} cards missing", "")
                     for language, sets in language_order] if len(languages) > 1 else [
        (missing, "cards missing", "")]
    # Missing cards on order, as the set tiles count them, if there are any.
    on_order = sum(_ordered_from(c, ordered or {}) is not None
                   for r in shown for c in r["missing"])
    ordered_tiles = [(on_order, "cards ordered", " ordered")] if on_order else []
    stats = "".join(f'<div class="stat{cls}"><b>{v}</b><span>{e(label)}</span></div>'
                    for v, label, cls in (
        (f"{int(overall)}%" if total else "–", "complete overall", f" overall {_tier(overall)}"),
        *missing_tiles, *ordered_tiles, (len(shown), "sets", ""),
        (f"{owned}/{total}", "cards owned", "")))
    spare_sets = [r for r in [*results, *below] if r.get("spares")]
    if spare_sets:
        copies = sum(c["spares"] for r in spare_sets for c in r["spares"])
        stats += (f'<a class="stat" href="{SPARES_HTML_NAME}"><b>{copies}</b>'
                  f'<span>spares →</span></a>')
    legend = "".join(f'<span class="t{len(TIERS) - 1 - i}">{label}</span>'
                     for i, (_, label) in enumerate(TIERS))
    if ordered:
        legend += '<span class="ord">Ordered</span>'
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(site_nav.page_title("Missing cards"))}</title>'
        f'<style>{HTML_STYLE}{BADGE_CSS}{site_nav.NAV_CSS}</style></head><body>'
        + site_nav.nav_html("missing_cards.html") + '<main>',
        '<header class="top"><div class="intro"><h1>Missing cards</h1>'
        f'<p class="sub">Sets under {hide_below:g}% complete are left out · updated '
        f'{datetime.datetime.now():%d %b %Y, %H:%M}<span id="prices-asof"></span></p></div>'
        f'<div class="stats">{stats}</div></header>',
        '<div class="controls"><label class="switch"><input type="checkbox" id="pics" checked><i></i>'
        'Show card pictures</label>'
        '<label class="switch"><input type="checkbox" id="prices" checked><i></i>'
        'Show prices</label>'
        '<label>Sort <select id="sort"><option value="pct">Most complete</option>'
        '<option value="missing">Fewest missing</option><option value="name">Set name</option>'
        '<option value="code">Set number</option>'
        f'</select></label><div class="legend">{legend}</div></div>',
    ]
    for n, (language, sets) in enumerate(language_order):
        sub = [f"{sum(r['owned_count'] for r in sets)} cards owned", f"{len(sets)} set(s)",
               f"{sum(len(r['missing']) for r in sets)} missing"]
        if hidden.get(language):
            sub.append(f"{hidden[language]} set(s) under {hide_below:g}% hidden")
        parts.append(f"<section><h2>{e(language)}</h2>"
                     f'<p class="lang-sub">{" · ".join(sub)}</p>')
        series = {}
        for r in sets:
            series.setdefault(r.get("series") or "Other", []).append(r)
        # Newest series first, by its latest set.
        for m, (name, group) in enumerate(sorted(
                series.items(), key=lambda kv: max(r.get("released") or "" for r in kv[1]),
                reverse=True)):
            parts.append(f'<h3>{e(name)} <span>{len(group)} set(s)</span></h3>'
                         + _set_group(group, f"s{n}-{m}", ordered))
        parts.append('<p class="hint">Pick a set to see the cards it\'s missing.</p></section>')
    if unmatched:
        items = "".join(f"<li>{e(n)} ({e(lang)}): {e(why)}</li>" for n, lang, why in unmatched)
        parts.append(f'<details class="unmatched"><summary>Couldn\'t check {len(unmatched)} '
                     f"set(s)</summary><ul>{items}</ul></details>")
    parts.append(f"</main>{prices_block(prices or {'cards': {}})}"
                 f"<script>{HTML_SCRIPT}</script></body></html>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


# --------------------------------------------------------------------- CLI --

def build_arg_parser():
    p = argparse.ArgumentParser(
        description="List the Pokémon TCG cards missing from each set in a RareCandy collection.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv", help="A CSV already exported with RareCandyExporter.")
    src.add_argument("--profile", help="RareCandy profile name or URL; runs RareCandyExporter "
                                       "(vendor/RareCandyExporter) to export it first.")
    p.add_argument("--export-csv", default=data_path("rarecandy_export.csv"),
                   help="Where --profile saves the RareCandy export (default: %(default)s).")
    p.add_argument("--headful", action="store_true",
                   help="With --profile, open a browser to sign in to RareCandy, so the export "
                        "can say which finish each MEGA Dream ex card is (the login is then "
                        "cached for later runs).")
    p.add_argument("--set", dest="sets", action="append", default=[], metavar="NAME",
                   help="Only check this RareCandy set name (repeatable). Default: every set "
                        "in the collection.")
    p.add_argument("--map", dest="maps", action="append", default=[], metavar="NAME=CODE",
                   help="Map a RareCandy set name to a TCGdex set code for this run "
                        "(repeatable), on top of set_map.json.")
    p.add_argument("--set-map", default=DEFAULT_SET_MAP,
                   help="Set name -> TCGdex code overrides file (default: set_map.json).")
    p.add_argument("--min-complete", type=float, default=70, metavar="PERCENT",
                   help="Only list sets you already own at least this percentage of "
                        "(default: %(default)g). 0 lists every set you own a card from.")
    p.add_argument("--out", default=data_path("missing_cards.csv"),
                   help="CSV to write the missing cards to (default: %(default)s).")
    p.add_argument("--prints-out", metavar="FILE",
                   help="CSV of the missing cards print by print, for wants_list.py: MEGA Dream "
                        "ex's reverse holos as their own rows when the export says each copy's "
                        "finish (default: missing_prints.csv next to --out).")
    p.add_argument("--html", metavar="FILE",
                   help="Page giving an overview of every set: how complete it is, how many "
                        "cards it's missing, and those cards, with pictures if you want them "
                        "(default: missing_cards.html in a pages/ folder next to --out).")
    p.add_argument("--html-min-complete", type=float, default=10, metavar="PERCENT",
                   help="Leave sets under this percentage complete off the --html page "
                        "(default: %(default)g).")
    p.add_argument("--html-hide", nargs="*", default=list(HTML_HIDDEN_SETS), metavar="SET_ID",
                   help="Leave these TCGdex set ids off the --html page however complete they "
                        f"are (default: {' '.join(HTML_HIDDEN_SETS)}, the Mega Evolution "
                        "promos). With no ids, hides none.")
    p.add_argument("--spares-out", metavar="FILE",
                   help="CSV of the cards you own more than once, with how many copies are "
                        "spare, for price_search.py to price (default: spares.csv next to "
                        "--out).")
    p.add_argument("--spares-min-price", type=float, default=1, metavar="AMOUNT",
                   help="On the spares page, spares in a set's main numbering (not past it) "
                        "worth this or less each at Pulse prices, or unpriced, count as bulk "
                        "(default: %(default)g).")
    p.add_argument("--no-english-names", dest="english_names", action="store_false",
                   help="Skip looking up English names for non-English cards (saves "
                        "Cardmarket's ~14 MB product list and one TCGdex request per card).")
    p.add_argument("--no-rarities", dest="rarities", action="store_false",
                   help="Skip looking up each missing card's rarity for the set overview's "
                        "card pictures (one TCGdex request per card not looked up before).")
    p.add_argument("--json", metavar="FILE",
                   help="Also write the missing cards as JSON, grouped by set.")
    p.add_argument("--ordered", default=DEFAULT_ORDERED, metavar="FILE",
                   help="Cards on order (default: ordered.txt in ~/PokemonData, if it "
                        "exists). Any that are now in the collection are moved out to "
                        "--arrived.")
    p.add_argument("--arrived", metavar="FILE",
                   help="Where cards that have arrived go from --ordered (default: "
                        "ordered_arrived.txt next to it).")
    p.add_argument("--keep-ordered", dest="prune_ordered", action="store_false",
                   help="Leave --ordered as it is, even for cards now in the collection.")
    return p


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        # Same as binder_cover's main(): a legacy Windows console codepage
        # can't encode Japanese card names, so print '?' instead of crashing.
        sys.stdout.reconfigure(errors="replace")
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if not 0 <= args.min_complete <= 100:
        parser.error("--min-complete must be between 0 and 100.")

    csv_path = args.csv
    if args.profile:
        run_exporter(args.profile, args.export_csv, headful=args.headful)
        csv_path = args.export_csv

    set_map = load_set_map(args.set_map)
    for m in args.maps:
        name, sep, code = m.partition("=")
        if not sep or not name.strip() or not code.strip():
            sys.exit(f'Invalid --map "{m}": expected "Set Name=CODE".')
        set_map.setdefault("cli", {})[name.strip().lower()] = code.strip()

    language_of = language_fixer(set_map)
    finishes, copies, rarities = {}, {}, {}
    owned = read_owned(csv_path, finishes, copies, rarities, language_of)
    if args.sets:
        wanted = {s.lower() for s in args.sets}
        owned = {k: v for k, v in owned.items() if k[0].lower() in wanted}
    if not owned:
        sys.exit("No matching sets found in the export.")

    results, unmatched = find_missing(owned, set_map, finishes, copies)
    if args.prune_ordered:
        prune_ordered(results, args.ordered, args.arrived)
    results, below = apply_threshold(results, args.min_complete)
    if args.english_names:
        add_english_names(results, DEFAULT_NAMES_CACHE,
                          spares_only=[r for r in below if r.get("spares")])
    if args.rarities:
        # Every set the overview shows, which goes further than --min-complete.
        shown = [r for r in below if on_overview(r, args.html_min_complete, args.html_hide)]
        add_rarities([*results, *shown], DEFAULT_RARITIES_CACHE,
                     spares_only=[r for r in below if r.get("spares") and r not in shown],
                     also=unrated_cards([*results, *below], rarities))
    print_report(results, unmatched, below, args.min_complete)
    ensure_parent(args.out)
    write_csv(results, args.out)
    print(f"Wrote {sum(len(r['missing']) for r in results)} row(s) to {os.path.abspath(args.out)}")
    prints_out = args.prints_out or os.path.join(os.path.dirname(os.path.abspath(args.out)),
                                                 PRINTS_NAME)
    ensure_parent(prints_out)
    write_prints_csv(results, prints_out)
    print(f"Wrote {sum(len(r.get('prints', r['missing'])) for r in results)} row(s) to "
          f"{os.path.abspath(prints_out)} for the wants list")
    spares_out = args.spares_out or os.path.join(os.path.dirname(os.path.abspath(args.out)),
                                                 SPARES_NAME)
    ensure_parent(spares_out)
    spares = write_spares_csv([*results, *below], spares_out)
    print(f"Wrote {spares} spare copies to {os.path.abspath(spares_out)}")
    spares_html = pages_path(os.path.dirname(os.path.abspath(spares_out)), SPARES_HTML_NAME)
    with open(spares_out, encoding="utf-8-sig", newline="") as f:
        write_spares_html(list(csv.DictReader(f)), read_spare_prices(
            os.path.join(os.path.dirname(os.path.abspath(args.out)), SPARE_PRICES_NAME)),
            spares_html, args.spares_min_price)
    print(f"Wrote the spares page to {spares_html}")
    html_out = args.html or pages_path(os.path.dirname(os.path.abspath(args.out)), HTML_NAME)
    ensure_parent(html_out)
    write_html(results, unmatched, html_out, below, args.min_complete, args.html_min_complete,
               read_ordered_shops(args.ordered),
               prices_for(os.path.dirname(os.path.abspath(args.out))), args.html_hide)
    print(f"Wrote the set overview to {os.path.abspath(html_out)}")
    binder_html = pages_path(os.path.dirname(os.path.abspath(args.out)), BINDER_HTML_NAME)
    # Only the sets worth hunting the rest of (--min-complete), as in missing_cards.csv.
    folder = os.path.dirname(os.path.abspath(args.out))
    n = write_binder_cards_csv(results, os.path.join(folder, BINDER_CARDS_NAME))
    print(f"Wrote {n} card(s) to {os.path.join(folder, BINDER_CARDS_NAME)} for their prices")
    variant_sets = {f'{r["set_id"]}|{r["language"]}' for r in results if r.get("variants")}
    n = write_binder_html(binder_data(results, read_ordered_shops(args.ordered), rarities,
                                      cache_reverse_pictures(folder, variant_sets)), binder_html,
                          prices_for(folder, binder=True))
    print(f"Wrote {n} binder(s) to {binder_html}")
    cards = read_cards(csv_path, language_of)
    if args.sets:
        cards = {k: v for k, v in cards.items() if k[0].lower() in wanted}
    distribution = os.path.join(folder, DISTRIBUTION_NAME)
    write_distribution_csv(cards, [*results, *below], set_map, distribution,
                           os.path.join(folder, DISTRIBUTION_CARDS_NAME))
    if args.rarities:
        set_rarities(os.path.join(folder, SET_RARITIES_NAME))
    distribution_html = pages_path(folder, DISTRIBUTION_HTML_NAME)
    n = build_distribution(folder, distribution, distribution_html)
    print(f"Wrote {n} set(s) to {distribution_html}")
    if args.json:
        ensure_parent(args.json)
        write_json(results, unmatched, args.json, below, args.min_complete)
        print(f"Wrote JSON to {os.path.abspath(args.json)}")


if __name__ == "__main__":
    main()
