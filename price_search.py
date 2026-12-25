#!/usr/bin/env python3
"""
Pokémon TCG Missing Card Price Search
-------------------------------------
Takes the missing cards written by missing_cards.py (its missing_cards.csv,
or the file from its --json flag) and asks
each marketplace plugin (in marketplaces/) which of them are for sale and at
what price, then lists every offer found, cheapest first per card, in one
currency.

Shipping isn't counted: prices are the listed item price only.

Usage examples:

  python price_search.py missing_cards.csv
  python price_search.py missing.json --marketplace deckdhq --cheapest-only
  python price_search.py --list-marketplaces

Run `python price_search.py --help` for the full flag list.
"""
import argparse
import concurrent.futures
import csv
import datetime
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from dataclasses import replace
from decimal import Decimal, ROUND_HALF_UP

import marketplaces
from marketplaces.base import (CONDITIONS, FINISH_NORMAL, MATCH_LEVELS, MATCH_UNCERTAIN, MissingCard, Offer,
                               SearchContext, finish_key)
from card_prices import BINDER_PRICES_NAME, OWNED_PRICES_NAME, SPARE_PRICES_NAME, read_card_prices, refresh_html, save_reverse_pictures
import site_nav
import spares_page
import binder_page
import distribution_page
from data_dir import data_path, ensure_parent, pages_path
from ordered import read_ordered, read_ordered_shops

DEFAULT_CACHE_DIR = data_path(".price_cache")
# Cards already bought but not yet in the collection (see ordered.py).
DEFAULT_ORDERED = data_path("ordered.txt")
DEFAULT_MISSING = data_path("missing_cards.csv")
# Same free exchange-rate service RareCandyExporter's --currency uses (it has
# since moved from api.frankfurter.app, which now redirects here).
RATES_URL = "https://api.frankfurter.dev/v1/latest?from={src}&to={dst}"
PENNY = Decimal("0.01")


# ---------------------------------------------------------------- settings --

DEFAULT_ENV_FILE = data_path(".env")


def load_env_file(path, environ=os.environ):
    """Copy KEY=value lines from a .env file into `environ`, so settings such
    as API keys can live in a git-ignored file instead of the shell. A
    variable already set in the environment wins. Blank lines, # comments,
    an `export ` prefix and quotes around the value are allowed. A missing
    file is fine; returns the names it set."""
    loaded = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return loaded
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in environ:
            environ[key] = value
            loaded.append(key)
    return loaded


# ------------------------------------------------------------------ input --

# missing_cards.py's print languages -> TCGdex dataset, for reading its CSV
# (the JSON carries tcgdex_lang itself). Other languages use the English list.
CSV_LANGUAGE_TO_TCGDEX = {"english": "en", "japanese": "ja", "chinese": "zh-tw", "korean": "ko"}


def read_missing_csv(f):
    """The same {"sets": [...]} shape as the JSON, rebuilt from missing_cards.csv."""
    sets = {}
    for row in csv.DictReader(f):
        set_name, set_id, language = row["Set Name"], row["TCGdex Set"], row["Language"]
        entry = sets.setdefault((set_name, set_id, language), {
            "set_id": set_id, "set_name": set_name, "language": language,
            "tcgdex_lang": CSV_LANGUAGE_TO_TCGDEX.get(language.strip().lower(), "en"),
            "missing": [],
        })
        entry["missing"].append({
            "card_id": row["TCGdex Card ID"], "set_id": set_id, "set_name": set_name,
            "local_id": row["Card Number"], "name": row["Card Name"],
            "language": language, "tcgdex_lang": entry["tcgdex_lang"],
            "name_en": row.get("English Name") or None,
            "finish": finish_key(row.get("Finish")),
        })
    return {"sets": list(sets.values())}


def load_missing(path, only_sets=()):
    """[(set_entry, [MissingCard, ...]), ...] from missing_cards.py's --json
    file or its missing_cards.csv, whichever `path` is."""
    # utf-8-sig: missing_cards.csv starts with a BOM so Excel reads it right.
    with open(path, encoding="utf-8-sig", newline="") as f:
        head = f.read(1)
        f.seek(0)
        if head in ("{", "["):
            data = json.load(f)
        else:
            try:
                data = read_missing_csv(f)
            except KeyError as e:
                sys.exit(f"{path} isn't missing_cards.py output: no {e} column. Give it "
                         "missing_cards.csv or the file written by `missing_cards.py --json FILE`.")
    wanted = {s.lower() for s in only_sets}
    groups = []
    for s in data.get("sets", []):
        if wanted and s["set_name"].lower() not in wanted and s["set_id"].lower() not in wanted:
            continue
        cards = [MissingCard.from_json(c) for c in s.get("missing", [])]
        if cards:
            groups.append((s, cards))
    return groups


# ---------------------------------------------------------------- plugins --

def select_plugins(available, requested, environ=os.environ):
    """(plugins to run, {id: reason} for ones skipped). With no --marketplace
    given, every plugin whose settings are present runs."""
    unknown = [r for r in requested if r not in available]
    if unknown:
        sys.exit(f"Unknown marketplace(s): {', '.join(unknown)}. "
                 "Run with --list-marketplaces to see what's available.")
    chosen, skipped = [], {}
    for pid in (requested or sorted(available)):
        plugin = available[pid]
        missing = plugin.missing_config(environ)
        if missing:
            skipped[pid] = f"needs {', '.join(missing)} set"
        else:
            chosen.append(plugin)
    return chosen, skipped


def run_plugin(plugin, groups, ctx):
    """All of one plugin's offers across every set, as (set index, Offer)
    pairs, plus how many sets failed. The set index keeps offers apart when
    two collections share TCGdex card ids (e.g. English and German prints both
    use the English dataset). Sets run one after another so a plugin's own
    requests stay paced. Progress goes to ctx.progress (stderr)."""
    offers, failures = [], 0
    todo = [(gi, set_entry, [c for c in cards if plugin.handles(c)])
            for gi, (set_entry, cards) in enumerate(groups)]
    todo = [t for t in todo if t[2]]
    noun = "price(s)" if plugin.price_guide else "offer(s)"
    if not todo:
        ctx.progress("nothing to search (none of the missing cards are in languages it sells)")
    else:
        ctx.progress(f"started: {len(todo)} set(s) to search")
    for n, (gi, set_entry, wanted) in enumerate(todo, 1):
        ids = {c.card_id for c in wanted}
        try:
            found = plugin.search_set(wanted, ctx)
        except Exception as e:  # noqa: BLE001 -- a broken plugin mustn't stop the others
            ctx.log(f"{set_entry['set_name']}: search failed: {e}")
            failures += 1
            continue
        before = len(offers)
        for o in found:
            if not isinstance(o, Offer) or o.card_id not in ids or o.match not in MATCH_LEVELS:
                ctx.log(f"ignoring malformed offer: {o!r}")
                continue
            o.marketplace = plugin.id
            offers.append((gi, o))
        ctx.progress(f"set {n}/{len(todo)} {set_entry['set_name']}: "
                     f"{len(offers) - before} {noun}")
    return offers, failures


def search_all(plugins, groups, make_ctx):
    """{plugin id: (offers, failed set count)}, running marketplaces in parallel
    and saying on stderr as each one finishes."""
    results = {}
    start = time.monotonic()
    ctxs = {p.id: make_ctx(p) for p in plugins}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(plugins))) as pool:
        futures = {pool.submit(run_plugin, p, groups, ctxs[p.id]): p for p in plugins}
        for fut in concurrent.futures.as_completed(futures):
            p = futures[fut]
            results[p.id] = fut.result()
            offers, failures = results[p.id]
            ctx = ctxs[p.id]
            noun = "price(s)" if p.price_guide else "offer(s)"
            failed = f", {failures} set(s) failed" if failures else ""
            left = [q.id for q in plugins if q.id not in results]
            waiting = f"; still waiting on {', '.join(left)}" if left else ""
            ctx.progress(f"done in {time.monotonic() - start:.0f}s: {len(offers)} {noun}{failed}, "
                         f"{ctx.pages_summary()} ({len(results)}/{len(plugins)} finished{waiting})")
    return results


# --------------------------------------------------------------- currency --

def fetch_rate(src, dst):
    # Its Cloudflare front refuses urllib's default User-Agent (error 1010).
    req = urllib.request.Request(RATES_URL.format(src=src, dst=dst),
                                 headers={"User-Agent": "Pokemon-MissingCardSearch"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return Decimal(str(json.load(resp)["rates"][dst]))


def exchange_rates(currencies, target, fetch=None):
    """{currency: rate into target}. A currency whose rate can't be fetched is
    left out, and its offers are listed without a converted price."""
    fetch = fetch or fetch_rate
    rates = {target: Decimal(1)}
    for cur in sorted(set(currencies) - {target}):
        try:
            rates[cur] = fetch(cur, target)
        except Exception as e:  # noqa: BLE001
            print(f"[currency] Couldn't get a {cur}->{target} rate ({e}); "
                  f"{cur} offers won't be ranked.")
    return rates


def converted(offer, rates):
    rate = rates.get(offer.currency.upper())
    return None if rate is None else (Decimal(str(offer.price)) * rate).quantize(PENNY, ROUND_HALF_UP)


# ----------------------------------------------------------------- output --

def rank_offers(groups, offers, rates, include_uncertain=False):
    """{(set index, card_id): [(converted price or None, Offer), ...]}
    cheapest first, graded slabs included; offers with no converted price
    go last."""
    ranked = {(gi, c.card_id): [] for gi, (_, cards) in enumerate(groups) for c in cards}
    for gi, o in offers:
        if o.match == MATCH_UNCERTAIN and not include_uncertain:
            continue
        ranked[(gi, o.card_id)].append((converted(o, rates), o))
    for lst in ranked.values():
        lst.sort(key=lambda po: (po[0] is None, po[0] or 0))
    return ranked


def print_report(groups, ranked, currency, plugin_results, skipped):
    print("\n" + "=" * 60)
    grand_total, grand_found, grand_missing = Decimal(0), 0, 0
    for gi, (set_entry, cards) in enumerate(groups):
        best = {c.card_id: ranked[(gi, c.card_id)] for c in cards}
        found = [c for c in cards if best[c.card_id]]
        total = sum((best[c.card_id][0][0] for c in found if best[c.card_id][0][0] is not None),
                    Decimal(0))
        grand_total += total
        grand_found += len(found)
        grand_missing += len(cards)
        print(f"\n{set_entry['set_name']} [{set_entry['set_id']}, {set_entry['language']}]: "
              f"{len(found)}/{len(cards)} missing card(s) for sale, "
              f"cheapest of each totals {currency} {total:.2f}")
        for c in cards:
            if best[c.card_id]:
                price, o = best[c.card_id][0]
                shown = f"{currency} {price:.2f}" if price is not None else f"{o.currency} {o.price}"
                graded = f" (graded {o.grade})" if o.grade else ""
                print(f"  #{c.local_id:<8} {c.name}  {shown} on {o.marketplace}{graded}")
                print(f"            {o.url}")
        not_found = [c.local_id for c in cards if not best[c.card_id]]
        if not_found:
            print(f"  Not found for sale: {', '.join('#' + n for n in not_found)}")
    print(f"\n{grand_found}/{grand_missing} missing card(s) found for sale; "
          f"buying the cheapest of each comes to {currency} {grand_total:.2f} before shipping.")
    for pid, (offers, failures) in sorted(plugin_results.items()):
        extra = f", {failures} set(s) failed" if failures else ""
        print(f"  {pid}: {len(offers)} offer(s){extra}")
    for pid, why in sorted(skipped.items()):
        print(f"  {pid}: skipped ({why})")


def print_guide_report(groups, ranked, currency, plugin_results, plugins=()):
    """Prices from price-guide marketplaces (one price per card, not
    listings), kept apart from the offers above."""
    print("\n" + "=" * 60)
    print("\nPrice guides: one price per card, not individual listings, so not counted "
          "in the totals above.")
    for p in plugins:
        print(f"  {p.id}: {p.guide_description}.")
    guides = {p.id: p.guide_prefix for p in plugins}
    for gi, (set_entry, cards) in enumerate(groups):
        priced = [(c, ranked[(gi, c.card_id)]) for c in cards if ranked[(gi, c.card_id)]]
        if not priced:
            continue
        total = sum((lst[0][0] for _, lst in priced if lst[0][0] is not None), Decimal(0))
        print(f"\n{set_entry['set_name']} [{set_entry['set_id']}, {set_entry['language']}]: "
              f"{len(priced)}/{len(cards)} missing card(s) priced, together {currency} {total:.2f}")
        for c, lst in priced:
            price, o = lst[0]
            shown = f"{currency} {price:.2f}" if price is not None else f"{o.currency} {o.price}"
            prefix = guides.get(o.marketplace, "from ")
            print(f"  #{c.local_id:<8} {c.name}  {prefix}{shown} on {o.marketplace}")
    for pid, (offers, failures) in sorted(plugin_results.items()):
        extra = f", {failures} set(s) failed" if failures else ""
        print(f"  {pid}: {len(offers)} price(s){extra}")


# Starts the stand-in id of a card TCGdex doesn't have, which isn't written out.
NO_ID = "?"


def write_csv(groups, ranked, currency, path, cheapest_only=False):
    cols = ["Set Name", "TCGdex Set", "Language", "Card Number", "Card Name", "TCGdex Card ID",
            "Marketplace", f"Price ({currency})", "Listed Price", "Listed Currency", "Condition",
            "Grade", "Seller", "Quantity", "Match", "Listing Title", "URL"]
    rows = 0
    # utf-8-sig (with a BOM) so Excel on Windows reads Japanese card names.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for gi, (set_entry, cards) in enumerate(groups):
            for c in cards:
                offers = ranked[(gi, c.card_id)]
                if cheapest_only:
                    offers = offers[:1]
                for price, o in offers:
                    w.writerow([set_entry["set_name"], set_entry["set_id"], c.language, c.local_id, c.name,
                                "" if c.card_id.startswith(NO_ID) else c.card_id, o.marketplace, "" if price is None else f"{price:.2f}",
                                str(o.price), o.currency, o.condition or "", o.grade or "",
                                o.seller or "",
                                "" if o.quantity is None else o.quantity, o.match, o.title, o.url])
                    rows += 1
    return rows


def read_offers_csv(groups, path):
    """(ranked, currency, marketplace ids) rebuilt from a CSV written by
    write_csv, in rank_offers' shape, for redrawing the HTML table without
    searching again. Rows for cards no longer in `groups` (bought since, or
    another --set) are dropped. (None, None, set()) if there's no file."""
    ranked = {(gi, c.card_id): [] for gi, (_, cards) in enumerate(groups) for c in cards}
    where = {(c.set_id, c.language, c.card_id): gi
             for gi, (_, cards) in enumerate(groups) for c in cards}
    try:
        f = open(path, encoding="utf-8-sig", newline="")
    except FileNotFoundError:
        return None, None, set()
    ids = set()
    with f:
        reader = csv.DictReader(f)
        price_col = next((c for c in reader.fieldnames or [] if c.startswith("Price (")), None)
        if price_col is None:
            sys.exit(f"{path} isn't a price_search.py CSV: no Price column.")
        for row in reader:
            gi = where.get((row["TCGdex Set"], row["Language"], row["TCGdex Card ID"]))
            if gi is None:
                continue
            o = Offer(marketplace=row["Marketplace"], card_id=row["TCGdex Card ID"], url=row["URL"],
                      price=Decimal(row["Listed Price"]), currency=row["Listed Currency"],
                      title=row["Listing Title"], match=row["Match"],
                      condition=row["Condition"] or None, grade=row["Grade"] or None,
                      seller=row["Seller"] or None,
                      quantity=int(row["Quantity"]) if row["Quantity"] else None)
            ranked[(gi, o.card_id)].append((Decimal(row[price_col]) if row[price_col] else None, o))
            ids.add(o.marketplace)
    for lst in ranked.values():
        lst.sort(key=lambda po: (po[0] is None, po[0] or 0))
    return ranked, price_col[len("Price ("):-1], ids


def redraw_html(groups, available, args):
    """--html-only: write the HTML table from the last run's CSVs."""
    listing_ranked, listing_currency, listing_ids = read_offers_csv(groups, args.out)
    guide_ranked, guide_currency, guide_ids = read_offers_csv(groups, args.guide_out)
    if listing_ranked is None and guide_ranked is None:
        sys.exit(f"Nothing to redraw from: neither {args.out} nor {args.guide_out} exists. "
                 "Run a search first.")
    currency = listing_currency or guide_currency
    unknown = sorted((listing_ids | guide_ids) - set(available))
    if unknown:
        print(f"Left out marketplace(s) no longer installed: {', '.join(unknown)}.")
    # The marketplaces a search would run, so shops that had none of the
    # cards still get their (empty) column, plus any others in the CSVs.
    plugins, _ = select_plugins(available, args.marketplaces)
    plugins += [available[pid] for pid in sorted((listing_ids | guide_ids) & set(available)
                                                 - {p.id for p in plugins})]
    html_out = args.html_out or pages_path(os.path.dirname(os.path.abspath(args.out)), "price_table.html")
    write_html(groups, listing_ranked, guide_ranked, plugins, currency, html_out,
               ordered=read_ordered_shops(args.ordered))
    print(f"Redrew the price table from {args.out} and {args.guide_out} (no marketplaces "
          f"searched) to {os.path.abspath(html_out)}")
    refresh_overview(args)


def spares_paths(args):
    """(spares.csv from missing_cards.py, spare_prices.csv to write): next
    to the missing cards file and --guide-out unless given."""
    return (args.spares or os.path.join(os.path.dirname(os.path.abspath(args.missing_json)),
                                        "spares.csv"),
            args.spare_prices_out or os.path.join(os.path.dirname(os.path.abspath(args.guide_out)),
                                                  SPARE_PRICES_NAME))


# Every card of the binder page's sets, which missing_cards.py writes.
SET_CARDS_NAME = "binder_cards.csv"


def binder_paths(args):
    """(binder_cards.csv from missing_cards.py, binder_prices.csv to
    write): next to the missing cards file and --guide-out."""
    return (os.path.join(os.path.dirname(os.path.abspath(args.missing_json)), SET_CARDS_NAME),
            os.path.join(os.path.dirname(os.path.abspath(args.guide_out)), BINDER_PRICES_NAME))


def whole_sets(path):
    """{(set id, language): every card of the set} from missing_cards.py's
    binder_cards.csv, for matching sets TCGdex doesn't have yet (see
    marketplaces/cardmarket.py); {} if it isn't there."""
    if not os.path.isfile(path):
        return {}
    return {(s["set_id"], s["language"]): cards for s, cards in load_missing(path)}


# The price guides every binder card is priced with, when they're running.
BINDER_GUIDES = ("pulseapi", "cardmarket")


def price_binder(plugins, make_ctx, currency, args):
    """Price every card of the binder page's sets (missing_cards.py's
    binder_cards.csv) with PulseAPI and Cardmarket's price guide into
    binder_prices.csv (price_guide.csv's columns), for the page's price
    labels, card windows and inside covers' totals. PulseAPI reads whole
    sets, already read for the missing cards, so it costs few requests if
    any; Cardmarket looks each card up on TCGdex once a month. Returns the
    number of prices written, or None if nothing was priced."""
    guides = [p for p in plugins if p.id in BINDER_GUIDES]
    cards_in, prices_out = binder_paths(args)
    if not guides or not os.path.isfile(cards_in):
        return None
    groups = load_missing(cards_in, args.sets)
    if not groups:
        return None
    print(f"Pricing the binder page's {sum(len(cards) for _, cards in groups)} card(s) "
          f"with {' and '.join(p.name for p in guides)}...")
    found, failures = [], 0
    for plugin in guides:
        got, failed = run_plugin(plugin, groups, make_ctx(plugin))
        found += got
        failures += failed
    rates = exchange_rates({o.currency.upper() for _, o in found}, currency)
    ranked = rank_offers(groups, found, rates, args.include_uncertain)
    ensure_parent(prices_out)
    # PulseAPI's pictures of the reverse holos, for missing_cards.py's next page.
    pictures = {}
    for plugin in guides:
        pictures.update(make_ctx(plugin).state.get("reverse_pictures", {}))
    if any(pictures.values()):
        save_reverse_pictures(os.path.dirname(os.path.abspath(prices_out)), pictures)
    rows = write_csv(groups, ranked, currency, prices_out)
    failed = f" ({failures} set(s) failed)" if failures else ""
    print(f"Wrote {rows} binder price(s){failed} to {os.path.abspath(prices_out)}")
    return rows


def price_owned(plugins, make_ctx, currency, args):
    """Price every print of every card owned (missing_cards.py's
    distribution_cards.csv) with PulseAPI and Cardmarket's price guide into
    owned_prices.csv (price_guide.csv's columns), for value_history.py. Sets
    already read for the missing cards and the binder page cost no more
    requests. A card TCGdex doesn't have is priced by PulseAPI only. Returns
    the number of prices written, or None if nothing was priced."""
    guides = [p for p in plugins if p.id in BINDER_GUIDES]
    folder = os.path.dirname(os.path.abspath(args.missing_json))
    cards_in = os.path.join(folder, distribution_page.CARDS_NAME)
    if not guides or not os.path.isfile(cards_in):
        return None
    # A set with no TCGdex id goes by its name, as in read_distribution_sets.
    groups = [(s, [replace(c, set_id=c.set_id or c.set_name, card_id=c.card_id or NO_ID + c.local_id)
                   for c in cards]) for s, cards in load_missing(cards_in, args.sets)]
    if not groups:
        return None
    print(f"Pricing every print of the {sum(len(cards) for _, cards in groups)} card(s) owned "
          f"with {' and '.join(p.name for p in guides)}...")
    found, failures = [], 0
    for plugin in guides:
        wanted = groups if plugin.id == "pulseapi" else [
            (s, [c for c in cards if not c.card_id.startswith(NO_ID)]) for s, cards in groups]
        ctx = make_ctx(plugin)
        ctx.state["every_print"] = True
        try:
            got, failed = run_plugin(plugin, wanted, ctx)
        finally:
            del ctx.state["every_print"]
        found += got
        failures += failed
    rates = exchange_rates({o.currency.upper() for _, o in found}, currency)
    prices_out = os.path.join(os.path.dirname(os.path.abspath(args.guide_out)), OWNED_PRICES_NAME)
    ensure_parent(prices_out)
    rows = write_csv(groups, rank_offers(groups, found, rates, args.include_uncertain), currency, prices_out)
    failed = f" ({failures} set(s) failed)" if failures else ""
    print(f"Wrote {rows} owned price(s){failed} to {os.path.abspath(prices_out)}")
    return rows


def read_distribution_sets(plugins, make_ctx, args):
    """Read the distribution page's sets from PulseAPI, where they're due
    it, for the rarities each has and its single cards' pictures and links
    (see distribution_page.read_pulse_sets), and rewrite the page."""
    pulse = next((p for p in plugins if p.id == "pulseapi"), None)
    folder = os.path.dirname(os.path.abspath(args.missing_json))
    cards = os.path.join(folder, distribution_page.CARDS_NAME)
    if pulse is None or not os.path.isfile(cards):
        return
    # A set with no TCGdex id goes by its name, so PulseAPI's is remembered for it.
    groups = [(s, [replace(c, set_id=c.set_id or c.set_name) for c in found])
              for s, found in load_missing(cards, args.sets)]
    read, failed = distribution_page.read_pulse_sets(pulse, make_ctx(pulse), groups, folder)
    print(f"Read {read} set(s) from PulseAPI for the distribution page"
          + (f" ({failed} failed, to be tried again next time)" if failed else ""))
    if distribution_page.build(folder) is not None:
        print("Updated the distribution page")


def price_spares(plugins, make_ctx, currency, args):
    """Price the cards in missing_cards.py's spares.csv with PulseAPI, if it
    ran, into spare_prices.csv (price_guide.csv's columns) for the overview's
    Spares section. Each set PulseAPI read for the missing cards is reused,
    so this costs requests only for sets with spares but nothing missing.
    Only plain prints are priced: PulseAPI's price is the standard print's.
    Returns the number of prices written, or None if nothing was priced."""
    pulse = next((p for p in plugins if p.id == "pulseapi"), None)
    spares_in, spares_out = spares_paths(args)
    if pulse is None or not os.path.isfile(spares_in):
        return None
    groups = [(s, [c for c in cards if c.finish in (None, FINISH_NORMAL)])
              for s, cards in load_missing(spares_in, args.sets)]
    groups = [(s, cards) for s, cards in groups if cards]
    if not groups:
        return None
    print(f"Pricing {sum(len(cards) for _, cards in groups)} spare card(s) with PulseAPI...")
    found, failures = run_plugin(pulse, groups, make_ctx(pulse))
    rates = exchange_rates({o.currency.upper() for _, o in found}, currency)
    ranked = rank_offers(groups, found, rates, args.include_uncertain)
    ensure_parent(spares_out)
    rows = write_csv(groups, ranked, currency, spares_out)
    failed = f" ({failures} set(s) failed)" if failures else ""
    print(f"Wrote {rows} spare price(s){failed} to {os.path.abspath(spares_out)}")
    page = pages_path(os.path.dirname(os.path.abspath(spares_in)), spares_page.PAGE_NAME)
    if spares_page.build(spares_in, spares_out, page) is not None:
        print(f"Updated the spares page {page}")
    return rows


def refresh_overview(args):
    """Put the prices just written into missing_cards.html and binder.html
    (in pages/ next to the missing cards file), where missing_cards.py has
    written them."""
    overview = pages_path(os.path.dirname(os.path.abspath(args.missing_json)),
                          "missing_cards.html")
    prices = read_card_prices(args.out, args.guide_out, spares_path=spares_paths(args)[1])
    if refresh_html(overview, prices):
        print(f"Updated the prices on {overview}")
    # The binder page has every card's price too, for its labels and totals.
    binder = os.path.join(os.path.dirname(overview), binder_page.PAGE_NAME)
    if refresh_html(binder, read_card_prices(args.out, args.guide_out,
                                             spares_path=spares_paths(args)[1],
                                             binder_path=binder_paths(args)[1])):
        print(f"Updated the prices on {binder}")


CURRENCY_SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$", "JPY": "¥"}

HTML_STYLE = """
:root { --bg: #fff; --fg: #1d1d1f; --muted: #6e6e73; --line: #d9d9de; --head: #f2f2f5;
        --set: #e6ecf5; --best: #d4f5dc; --best-fg: #0b5d1e; --link: #0a58ca;
        --over: #b3261e; --under: #0b6b2e; --ordered: #ffe8d4; --ordered-fg: #b35a0f; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #151517; --fg: #ececf0; --muted: #9a9aa2; --line: #34343a; --head: #202024;
          --set: #1f2a3a; --best: #174a26; --best-fg: #b8f0c6; --link: #7fb2ff;
          --over: #ff8a80; --under: #7ee2a0; --ordered: #3d2612; --ordered-fg: #f5a050; }
}
body { margin: 0; background: var(--bg); color: var(--fg);
       font: 13px/1.35 system-ui, -apple-system, "Segoe UI", sans-serif; }
.page { padding: 28px 16px 16px; }
.page .col { max-width: 1148px; margin: 0 auto; }  /* the header bar's column; the table stays full width */
@media (max-width: 640px) { .page { padding: 20px 16px 16px; } }
h1 { font-size: 20px; margin: 0 0 4px; }
p { margin: 4px 0; color: var(--muted); }
label { display: inline-block; margin: 8px 16px 12px 0; }
table { border-collapse: collapse; min-width: 100%; }
th, td { border-bottom: 1px solid var(--line); padding: 4px 6px; text-align: left;
         vertical-align: top; }
thead th { position: sticky; top: 0; z-index: 1; background: var(--head); vertical-align: bottom;
           box-shadow: inset 0 -1px var(--line); max-width: 7em; font-size: 12px; }
thead th small { font-weight: normal; }
td.card { min-width: 9em; max-width: 14em; }
tfoot th, tfoot td { background: var(--head); font-weight: 600; border-top: 2px solid var(--line); }
tfoot small { font-weight: normal; }
tr.set th { background: var(--set); font-weight: 600; }
tr.set th div { display: inline-block; position: sticky; left: 6px; }
.stick { position: sticky; z-index: 1; background: var(--bg); }
.stick.edge { box-shadow: inset -1px 0 var(--line); }
thead th.stick { z-index: 3; background: var(--head); }
tfoot .stick { background: var(--head); }
thead th.stick.edge { box-shadow: inset -1px 0 var(--line), inset 0 -1px var(--line); }
td.guide.market, td.guide.market a { color: var(--fg); font-weight: 700; }
tr.set th span { font-weight: normal; color: var(--muted); }
td.num { white-space: nowrap; color: var(--muted); }
td.price { white-space: nowrap; }
td.price small { white-space: normal; max-width: 7em; }
td.best { background: var(--best); }
td.best a { color: var(--best-fg); font-weight: 600; }
td.guide, td.guide a { color: var(--muted); }
span.over { color: var(--over); font-weight: 600; font-size: 11px; }
span.under { color: var(--under); font-weight: 600; font-size: 11px; }
a { color: var(--link); text-decoration: none; }
a:hover { text-decoration: underline; }
small { display: block; color: var(--muted); font-size: 11px; }
body.for-sale-only tr.unsold { display: none; }
body.hide-ordered tr.ordered { display: none; }
tr.ordered td:not(.best) { background: var(--ordered); }
tr.ordered td.card, tr.ordered td.num { color: var(--ordered-fg); }
span.ordered { display: inline-block; margin-left: 4px; padding: 0 5px; border-radius: 8px;
               background: var(--ordered-fg); color: var(--bg); font-size: 10px; font-weight: 600;
               text-transform: uppercase; letter-spacing: .03em; }
td.ordered-from a, td.ordered-from span.here { display: inline-block; padding: 0 5px;
               border: 2px solid var(--ordered-fg); border-radius: 999px; }
td.ordered-from span.here { color: var(--ordered-fg); font-size: 10px; font-weight: 600; }
/* A played copy (LP or worse): red, even where it's the cheapest or on an ordered row. */
tr td.price.worn { background: color-mix(in srgb, var(--over) 16%, var(--bg)); box-shadow: inset 3px 0 var(--over); }
td.price.worn a { color: var(--over); }
span.worn { display: inline-block; padding: 0 5px; border-radius: 4px; background: var(--over);
            color: var(--bg); font-size: 12px; font-weight: 700; }
"""


def _money(amount, currency):
    return f"{CURRENCY_SYMBOLS.get(currency, currency + ' ')}{amount:.2f}"


def _html_cell(offers, currency, guide=False, best=False, prefix="from ", market=None, extra=""):
    """One marketplace's cell for one card: its cheapest offer, linked. A
    listing priced above `market` (the card's market price, if known) gets a
    ▲ and how far over it is beside its price, one below it a ▼ and how far
    under; the cell's colour doesn't change, so the cheapest-listing
    highlight still shows. A copy in worse than near mint condition turns the
    cell red instead, so it isn't bought by mistake. Kept short so the table
    stays narrow."""
    esc = html.escape
    if not offers:
        here = '<span class="here">ordered</span>' if "ordered-from" in extra else ""
        return f'<td class="{("price " + extra).strip()}">{here}</td>'
    price, o = offers[0]
    shown = _money(price, currency) if price is not None else f"{o.currency} {o.price}"
    side = None
    if not guide and market and price is not None and price != market:
        side = "over" if price > market else "under"
    more = len(offers) - 1
    notes = [o.grade, o.condition, more and f"+{more}"]
    worn = o.condition in CONDITIONS[1:]
    note = " · ".join(f'<span class="worn">{esc(n)}</span>' if worn and n == o.condition else esc(n)
                      for n in notes if n)
    note_title = " · ".join(n for n in [o.grade and f"graded {o.grade}", o.condition,
                                        more and f"{more} more listing(s)"] if n)
    marker = ""
    if side:
        arrow, word = ("▲", "above") if side == "over" else ("▼", "below")
        pct = int((abs(price - market) / market * 100).quantize(Decimal(1), ROUND_HALF_UP))
        marker = (f' <span class="{side}" title="{pct}% ({esc(_money(abs(price - market), currency))}) '
                  f'{word} the {esc(_money(market, currency))} market price">{arrow}{pct}%</span>')
    classes = ("price" + (" guide" if guide else "") + (" best" if best else "")
               + (f" {side}" if side else "") + (f" {extra}" if extra else "")
               + (" worn" if worn else ""))
    return (f'<td class="{classes}"><a href="{esc(o.url)}" title="{esc(o.title)}" target="_blank" '
            f'rel="noopener">{prefix if guide else ""}{esc(shown)}</a>{marker}'
            f'{f"<small title={chr(34)}{esc(note_title)}{chr(34)}>{note}</small>" if note else ""}</td>')


def _set_number_key(set_entry):
    """Sort key putting sets in set number order: M1L, M1S, M2, M2a, M3...
    (digits compared as numbers, so M10 comes after M9)."""
    parts = re.split(r"(\d+)", set_entry["set_id"].lower())
    return [int(x) if i % 2 else x for i, x in enumerate(parts)], set_entry["language"]


def _shop_key(name):
    """A shop name boiled down for matching: no accents, spaces or
    punctuation, in lower case ("Radam's Poké Stop" -> "radamspokestop")."""
    name = unicodedata.normalize("NFKD", name or "")
    return "".join(ch for ch in name if ch.isalnum()).casefold()


def _ordered_from(shops, plugins):
    """The ids of the marketplaces among `plugins` that `shops` (names as
    ordered.txt has them) are. A shop matches a marketplace whose name or id
    it starts, or is started by, so "Deckd" finds DeckdHQ."""
    keys = [k for k in map(_shop_key, shops) if k]
    return {p.id for p in plugins
            if any(k.startswith(m) or m.startswith(k)
                   for k in keys for m in (_shop_key(p.name), _shop_key(p.id)) if m)}


def write_html(groups, listing_ranked, guide_ranked, plugins, currency, path, ordered=frozenset()):
    """A table with one row per missing card and one column per marketplace.
    Each cell is that marketplace's cheapest copy, linked to the listing; the
    cheapest listing for the card is highlighted. Price-guide marketplaces get
    their own columns, before the shops, as "from" prices and are never
    highlighted. A market price guide (e.g. PulseAPI) comes first, straight
    after the card name, in bold, and stays in view with the card number and
    name when scrolling sideways. Cards whose TCGdex id is in `ordered`
    (lower case, the keys of read_ordered_shops) are shaded and tagged as
    already ordered, so they aren't bought twice; when `ordered` is a dict
    of the shops each was ordered from, those shops' cells are ringed. Sets come in set number order, and a menu
    re-sorts them by cards missing or by the cost of the cheapest listings."""
    esc = html.escape
    market_cols = [(p, True) for p in plugins if p.price_guide and p.market_reference]
    columns = (market_cols
               + [(p, True) for p in plugins if p.price_guide and not p.market_reference]
               + [(p, False) for p in plugins if not p.price_guide])
    # Classes for the columns that stay put when scrolling sideways: the
    # number, the card and any market price columns; the last gets an edge.
    sticky = ["stick"] * (2 + len(market_cols))
    sticky[-1] += " edge"
    col_class = {p.id: sticky[2 + i] + " market" for i, (p, _) in enumerate(market_cols)}
    head = "".join(f'<th{f" class={chr(34)}{col_class[p.id]}{chr(34)}" if p.id in col_class else ""}>'
                   f"{esc(p.name)}{f'<small>{esc(p.guide_label)}</small>' if g else ''}</th>"
                   for p, g in columns)
    body, grand_found, grand_cards, grand_total, n_ordered = [], 0, 0, Decimal(0), 0
    shop_totals = {p.id: [Decimal(0), 0] for p, _ in columns}  # [sum of cheapest copies, cards]
    market_ids = {p.id for p, g in columns if g and p.market_reference}
    for gi, (set_entry, cards) in enumerate(groups):
        rows, found, total = [], 0, Decimal(0)
        for c in cards:
            listed = listing_ranked[(gi, c.card_id)] if listing_ranked else []
            guided = guide_ranked[(gi, c.card_id)] if guide_ranked else []
            if listed:
                found += 1
                total += listed[0][0] or 0
            best_id = listed[0][1].marketplace if listed and listed[0][0] is not None else None
            market = next((po[0] for po in guided if po[0] is not None
                           and po[1].marketplace in market_ids), None)
            key = c.card_id.lower()
            bought_at = (_ordered_from(ordered.get(key) or [], [p for p, _ in columns])
                         if key in ordered and isinstance(ordered, dict) else set())
            cells = []
            for p, g in columns:
                mine = [po for po in (guided if g else listed) if po[1].marketplace == p.id]
                if mine and mine[0][0] is not None:
                    shop_totals[p.id][0] += mine[0][0]
                    shop_totals[p.id][1] += 1
                cells.append(_html_cell(mine, currency, guide=g, best=not g and p.id == best_id,
                                        prefix=p.guide_prefix, market=market,
                                        extra=" ".join(filter(None, [
                                            col_class.get(p.id), p.id in bought_at and "ordered-from"]))))
            if c.name_en and c.name_en != c.name:
                card = f'{esc(c.name_en)}<small>{esc(c.name)}</small>'
            else:
                card = esc(c.name)
            row_class = "sold" if listed else "unsold"
            if key in ordered:
                n_ordered += 1
                row_class += " ordered"
                where = ", ".join(ordered[key]) if isinstance(ordered, dict) else ""
                title = f"Ordered from {where}" if where else "Listed in ordered.txt"
                card += f'<span class="ordered" title="{esc(title)}">ordered</span>'
            rows.append(f'<tr class="{row_class}"><td class="num {sticky[0]}">'
                        f'#{esc(c.local_id)}</td><td class="card {sticky[1]}">{card}</td>'
                        f'{"".join(cells)}</tr>')
        grand_found += found
        grand_cards += len(cards)
        grand_total += total
        body.append((set_entry, len(cards), found, total, []))
        body[-1][4].append(f'<tr class="set"><th colspan="{2 + len(columns)}"><div>'
                    f'{esc(set_entry["set_name"])} <span>{esc(set_entry["set_id"])} · '
                    f'{esc(set_entry["language"])} · {found}/{len(cards)} for sale, cheapest of '
                    f'each {esc(_money(total, currency))}</span></div></th></tr>')
        body[-1][4].extend(rows)
    # One <tbody> per set, so the page's sort menu can move whole sets about.
    rank = {id(g[0]): i for i, g in enumerate(sorted(body, key=lambda g: _set_number_key(g[0])))}
    body = [f'<tbody data-set="{rank[id(s)]}" data-missing="{n}" data-unsold="{n - found}" '
            f'data-cost="{total}">\n' + "\n".join(trs) + "\n</tbody>"
            for s, n, found, total, trs in sorted(body, key=lambda g: rank[id(g[0])])]
    foot = "".join(
        f'<td class="{" ".join(filter(None, ["price", g and "guide", col_class.get(p.id)]))}">'
        f'{esc(p.guide_prefix) if g else ""}'
        f'{esc(_money(shop_totals[p.id][0], currency))}'
        f'<small>{shop_totals[p.id][1]} card(s)</small></td>' for p, g in columns)
    over_note = "".join(f" A ▲ marks a listing priced above {p.name}'s market price, a ▼ one "
                        f"below it." for p, g in columns if g and p.market_reference)
    guide_note = "".join(f" {p.name} shows {p.guide_description}." for p, g in columns if g)
    if guide_note:
        guide_note += (" Those price-guide columns aren't listings and don't count towards "
                       "the totals.")
    ordered_note = (f" {n_ordered} card(s) already ordered are shaded and tagged “ordered”, "
                    f"with the shop each was ordered from ringed." if n_ordered else "")
    ordered_stat = (f'<div class="stat"><b>{n_ordered}</b><span>already ordered</span></div>'
                    if n_ordered else "")
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(site_nav.page_title("Prices"))}</title>
<style>{HTML_STYLE}{site_nav.HEADER_CSS}{site_nav.NAV_CSS}</style>
</head>
<body>
{site_nav.nav_html("price_table.html")}
<div class="page">
<div class="col">
<header class="top"><div class="intro"><h1>Prices</h1>
<p class="sub">Every shop listing found for the missing cards · updated {datetime.datetime.now():%d %b %Y, %H:%M}</p></div>
<div class="stats"><div class="stat"><b>{grand_found}/{grand_cards}</b><span>missing cards for sale</span></div><div class="stat"><b>{esc(_money(grand_total, currency))}</b><span>cheapest of each, before shipping</span></div>{ordered_stat}</div></header>
<p>The cheapest listing for each card is
highlighted; click a price to open the listing.{ordered_note}{over_note}{guide_note}</p>
<label><input type="checkbox" id="only"> Only show cards that are for sale</label>
<label><input type="checkbox" id="hide-ordered"> Hide cards already ordered</label>
<label>Sort sets by <select id="sort">
<option value="set">Set number</option>
<option value="missing">Fewest cards missing</option>
<option value="cost" title="Sets with cards nobody has for sale come last">Cheapest to complete</option>
</select></label>
</div>
<table>
<thead><tr><th class="{sticky[0]}">#</th><th class="{sticky[1]}">Card</th>{head}</tr></thead>
{chr(10).join(body)}
<tfoot><tr><th colspan="2" class="{sticky[0]}">Total per shop<small>cheapest copy of each card it has</small></th>{foot}</tr></tfoot>
</table>
</div>
<script>
document.getElementById("only").addEventListener("change", function (e) {{
  document.body.classList.toggle("for-sale-only", e.target.checked);
}});
document.getElementById("hide-ordered").addEventListener("change", function (e) {{
  document.body.classList.toggle("hide-ordered", e.target.checked);
}});
document.getElementById("sort").addEventListener("change", function (e) {{
  var by = e.target.value, table = document.querySelector("table"), foot = table.tFoot;
  var sets = Array.prototype.slice.call(table.tBodies);
  function num(tb, key) {{ return parseFloat(tb.dataset[key]); }}
  sets.sort(function (a, b) {{
    var d = 0;
    if (by === "missing") d = num(a, "missing") - num(b, "missing");
    // A set can only be completed if every card is for sale somewhere.
    if (by === "cost") d = (num(a, "unsold") > 0) - (num(b, "unsold") > 0) || num(a, "cost") - num(b, "cost");
    return d || num(a, "set") - num(b, "set");
  }});
  sets.forEach(function (tb) {{ table.insertBefore(tb, foot); }});
}});
// Line the sticky columns up side by side: each sits right of the ones before it.
(function () {{
  var heads = document.querySelectorAll("thead th.stick"), left = 0, lefts = [];
  heads.forEach(function (th) {{ lefts.push(left); left += th.offsetWidth; }});
  document.querySelectorAll("tr").forEach(function (tr) {{
    var i = 0;
    tr.querySelectorAll(".stick").forEach(function (cell) {{
      cell.style.left = lefts[i] + "px";
      i += cell.colSpan || 1;
    }});
  }});
}})();
</script>
</body>
</html>
"""
    ensure_parent(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)


def list_marketplaces(available, environ=os.environ):
    if not available:
        print("No marketplace plugins installed yet (add one to marketplaces/).")
        return
    for pid, p in sorted(available.items()):
        langs = ", ".join(sorted(p.languages)) if p.languages else "all"
        missing = p.missing_config(environ)
        state = f"needs {', '.join(missing)} set" if missing else "ready"
        print(f"{pid:<14} {p.name:<24} languages: {langs:<16} {state}")


# -------------------------------------------------------------------- CLI --

def build_arg_parser():
    p = argparse.ArgumentParser(
        description="Search marketplaces for the cards listed by missing_cards.py --json.")
    p.add_argument("missing_json", nargs="?", default=DEFAULT_MISSING, metavar="MISSING_FILE",
                   help="missing_cards.csv, or the JSON written by missing_cards.py --json "
                        "(default: missing_cards.csv in ~/PokemonData).")
    p.add_argument("--marketplace", dest="marketplaces", action="append", default=[], metavar="ID",
                   help="Only search this marketplace (repeatable). Default: every marketplace "
                        "whose settings are present.")
    p.add_argument("--list-marketplaces", action="store_true",
                   help="List the installed marketplace plugins and exit.")
    p.add_argument("--set", dest="sets", action="append", default=[], metavar="NAME",
                   help="Only search this set, by name or TCGdex set id (repeatable).")
    p.add_argument("--currency", default="GBP",
                   help="Currency to compare prices in (default: %(default)s).")
    p.add_argument("--out", default=data_path("offers.csv"),
                   help="CSV to write the offers to (default: %(default)s).")
    p.add_argument("--guide-out", default=data_path("price_guide.csv"),
                   help="CSV for prices from price-guide marketplaces such as Cardmarket, which "
                        "publish one price per card rather than listings and are kept apart from "
                        "the offers (default: %(default)s).")
    p.add_argument("--spares", metavar="FILE",
                   help="Cards owned more than once, written by missing_cards.py, to price with "
                        "PulseAPI for the overview's Spares section (default: spares.csv next to "
                        "MISSING_FILE).")
    p.add_argument("--spare-prices-out", metavar="FILE",
                   help="CSV for the spares' PulseAPI prices, in --guide-out's format (default: "
                        "spare_prices.csv next to --guide-out).")
    p.add_argument("--html-out", metavar="FILE",
                   help="HTML table to write, one row per missing card and one column per "
                        "marketplace, each price linking to its listing (default: "
                        "price_table.html in a pages/ folder next to --out).")
    p.add_argument("--ordered", default=DEFAULT_ORDERED, metavar="FILE",
                   help="Cards already ordered, highlighted in the HTML table: one TCGdex card id "
                        "(M2a-003) per line (default: ordered.txt in ~/PokemonData, if it "
                        "exists).")
    p.add_argument("--html-only", action="store_true",
                   help="Don't search: redraw the HTML table from the CSVs the last run wrote "
                        "(--out and --guide-out), e.g. after editing ordered.txt or re-running "
                        "missing_cards.py.")
    p.add_argument("--cheapest-only", action="store_true",
                   help="Write only the cheapest offer per card instead of every offer.")
    p.add_argument("--include-uncertain", action="store_true",
                   help="Also count offers a marketplace isn't sure are the right print.")
    p.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR,
                   help="Where marketplace responses are cached (default: .price_cache in "
                        "~/PokemonData).")
    p.add_argument("--cache-ttl", type=float, default=6, metavar="HOURS",
                   help="Use cached responses younger than this without asking the site "
                        "(default: %(default)g). Older ones are checked with the site, which "
                        "answers 'not modified' for pages that haven't changed; 0 checks every "
                        "page.")
    p.add_argument("--no-cache", action="store_true",
                   help="Ignore the cache: download everything and save nothing.")
    p.add_argument("--env-file", default=DEFAULT_ENV_FILE, metavar="FILE",
                   help="File of KEY=value settings, such as PULSEAPI_KEY, read before the "
                        "marketplaces are chosen; variables already set in the environment win "
                        "(default: .env in ~/PokemonData).")
    p.add_argument("-v", "--verbose", action="store_true", help="Print every request made.")
    return p


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        # Same as missing_cards.py: a legacy Windows console codepage can't
        # encode Japanese card names, so print '?' instead of crashing.
        sys.stdout.reconfigure(errors="replace")
    args = build_arg_parser().parse_args(argv)
    load_env_file(args.env_file)
    available = marketplaces.discover()
    if args.list_marketplaces:
        list_marketplaces(available)
        return
    if not args.missing_json:
        sys.exit("Give missing_cards.csv, or the file written by `missing_cards.py --json FILE`.")

    currency = args.currency.upper()
    groups = load_missing(args.missing_json, args.sets)
    if not groups:
        sys.exit("No missing cards to search for in that file.")
    if args.html_only:
        redraw_html(groups, available, args)
        return
    plugins, skipped = select_plugins(available, args.marketplaces)
    for pid, why in sorted(skipped.items()):
        print(f"[{pid}] Skipped: {why}.")
    if not plugins:
        sys.exit("No marketplaces to search. Run with --list-marketplaces to see what's available.")

    n_cards = sum(len(cards) for _, cards in groups)
    print(f"Searching {', '.join(p.id for p in plugins)} for {n_cards} missing card(s) "
          f"across {len(groups)} set(s)...")
    cache_dir = None if args.no_cache else args.cache_dir
    rate_groups = {}  # shared by the plugins whose sites share a rate limit (Shopify's)
    sets = whole_sets(binder_paths(args)[0])
    ctxs = {}  # one per plugin, kept for pricing the spares after the search

    def make_ctx(p):
        if p.id not in ctxs:
            ctxs[p.id] = SearchContext(p, config={k: os.environ[k] for k in p.needs},
                                       rate_groups=rate_groups,
                                       cache_dir=cache_dir, cache_ttl=args.cache_ttl * 3600,
                                       verbose=args.verbose)
            ctxs[p.id].state["whole_sets"] = sets
        return ctxs[p.id]

    plugin_results = search_all(plugins, groups, make_ctx)

    guide_ids = {p.id for p in plugins if p.price_guide}
    offers = [pair for found, _ in plugin_results.values() for pair in found]
    rates = exchange_rates({o.currency.upper() for _, o in offers}, currency)
    listings = {pid: r for pid, r in plugin_results.items() if pid not in guide_ids}
    guides = {pid: r for pid, r in plugin_results.items() if pid in guide_ids}
    listing_ranked = guide_ranked = None
    if listings or not guides:
        listing_ranked = rank_offers(groups, [pair for found, _ in listings.values() for pair in found],
                                     rates, args.include_uncertain)
        print_report(groups, listing_ranked, currency, listings, skipped)
        ensure_parent(args.out)
        rows = write_csv(groups, listing_ranked, currency, args.out, args.cheapest_only)
        print(f"Wrote {rows} offer(s) to {os.path.abspath(args.out)}")
    if guides:
        guide_ranked = rank_offers(groups, [pair for found, _ in guides.values() for pair in found],
                                   rates, args.include_uncertain)
        print_guide_report(groups, guide_ranked, currency, guides,
                           [p for p in plugins if p.id in guide_ids])
        ensure_parent(args.guide_out)
        rows = write_csv(groups, guide_ranked, currency, args.guide_out)
        print(f"Wrote {rows} price guide price(s) to {os.path.abspath(args.guide_out)}")
    html_out = args.html_out or pages_path(os.path.dirname(os.path.abspath(args.out)), "price_table.html")
    write_html(groups, listing_ranked, guide_ranked, plugins, currency, html_out,
               ordered=read_ordered_shops(args.ordered))
    print(f"Wrote the price table to {os.path.abspath(html_out)}")
    price_spares(plugins, make_ctx, currency, args)
    price_binder(plugins, make_ctx, currency, args)
    price_owned(plugins, make_ctx, currency, args)
    read_distribution_sets(plugins, make_ctx, args)
    refresh_overview(args)

if __name__ == "__main__":
    main()
