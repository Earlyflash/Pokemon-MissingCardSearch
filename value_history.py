"""
Keeps each night's prices and what you own, for tracking the collection's value
------------------------------------------------------------------------------
price_search.py and missing_cards.py overwrite their CSVs every night. This
copies what they hold into value_history.db (SQLite) in the data folder, so
prices can be followed over time. nightly_search.sh runs it after the search:

  python value_history.py

It reads the prices in owned_prices.csv, binder_prices.csv,
spare_prices.csv and price_guide.csv, and the copies owned in distribution_cards.csv (with each
copy's finish from rarecandy_export.csv where it says). RareCandy's purchase
prices are wrong, so they're never read. The database stays in the data
folder: publish.sh doesn't upload it.

A night is filed under the date its prices were written, and recording it
again replaces it. So running this twice, or after a search that failed,
never files old prices under a new date; if the newest prices aren't today's
it says so and exits with 1.

Tables (money is in pence):

  nights   date, recorded_at, gbp_per_eur
  cards    id, card_id (TCGdex's, or "" if it has none), language, set_name,
           set_id, number, name, name_en
  prices   date, card, source, print, price, low, seen
             source "pulseapi": price is its UK market price for that print
               ("", "Holo", "Energy Reverse Holo", ...); seen is 0 when
               PulseAPI sent none that night and its last one was used
             source "cardmarket": price is the trend price (empty if there's
               none) and low the cheapest copy, any language or condition; print
               is "" or a reverse holo ("Energy Reverse Holo")
  owned    date, card, finish, copies
             finish is RareCandy's ("Normal", "Energy Reverse Holofoil"), or
             "" when it isn't known
"""
import argparse
import csv
import datetime
import os
import re
import sqlite3
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from card_prices import BINDER_PRICES_NAME, GUIDE_NAME, OWNED_PRICES_NAME, SPARE_PRICES_NAME
from data_dir import DATA_DIR
from marketplaces.cardmarket import PRINT_NOTE
from missing_cards import DISTRIBUTION_CARDS_NAME, normalize_number

DB_NAME = "value_history.db"
EXPORT_NAME = "rarecandy_export.csv"
PRICE_FILES = (OWNED_PRICES_NAME, BINDER_PRICES_NAME, SPARE_PRICES_NAME, GUIDE_NAME)
TREND = re.compile(r"\btrend EUR ([\d.]+)")
# "UK market price: Wurmple 004/193 (MEGA Dream ex) Energy Reverse Holo"
PRINT = re.compile(r"^.*\)\s*(?P<print>.*)$")
NOT_SENT = "(none sent today)"  # pulseapi.py's note on a price from an earlier night

SCHEMA = """
CREATE TABLE IF NOT EXISTS nights (
    date TEXT PRIMARY KEY, recorded_at TEXT NOT NULL, gbp_per_eur REAL);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY, card_id TEXT NOT NULL, language TEXT NOT NULL,
    set_name TEXT NOT NULL, set_id TEXT NOT NULL, number TEXT NOT NULL,
    name TEXT NOT NULL, name_en TEXT NOT NULL, key TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS prices (
    date TEXT NOT NULL REFERENCES nights(date) ON DELETE CASCADE,
    card INTEGER NOT NULL REFERENCES cards(id), source TEXT NOT NULL,
    print TEXT NOT NULL, price INTEGER, low INTEGER, seen INTEGER NOT NULL,
    PRIMARY KEY (date, card, source, print)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS owned (
    date TEXT NOT NULL REFERENCES nights(date) ON DELETE CASCADE,
    card INTEGER NOT NULL REFERENCES cards(id), finish TEXT NOT NULL,
    copies INTEGER NOT NULL,
    PRIMARY KEY (date, card, finish)) WITHOUT ROWID;
"""


def read_csv(path):
    """The rows of a CSV, or [] if there's no such file."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


def written_on(path):
    """The date a file was written, or None if there's no such file."""
    try:
        return datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
    except OSError:
        return None


def money(text):
    try:
        return Decimal(text)
    except (InvalidOperation, TypeError):
        return None


def pence(amount):
    return None if amount is None else int((amount * 100).quantize(Decimal(1), ROUND_HALF_UP))


def euro_rate(rows):
    """Pounds per euro, as the search converted them: from its dearest EUR
    price, since rounding to a penny skews the cheap ones (EUR 0.02 is
    GBP 0.02). None if no row was in EUR."""
    pairs = [(money(r["Listed Price"]), money(r["Price (GBP)"])) for r in rows if r["Listed Currency"] == "EUR"]
    pairs = [(eur, gbp) for eur, gbp in pairs if eur and gbp]
    if not pairs:
        return None
    eur, gbp = max(pairs)
    return gbp / eur


def price_rows(rows, rate):
    """{(card key, source, print): [price, low, seen]} from the price CSVs'
    rows. The files overlap, and a card can have two listings of one print:
    the lowest is kept, as on the pages."""
    out = {}
    for r in rows:
        listed, title = money(r["Price (GBP)"]), r["Listing Title"] or ""
        if listed is None:
            continue
        if r["Marketplace"] == "pulseapi":
            m = PRINT.match(title)
            key, row = (m.group("print") if m else ""), [pence(listed), None, int(NOT_SENT not in title)]
        elif r["Marketplace"] == "cardmarket":
            m = TREND.search(title)
            trend = Decimal(m.group(1)) * rate if m and rate else None
            key, row = title.partition(PRINT_NOTE)[2], [pence(trend), pence(listed), 1]
        else:
            continue
        key = (card_key(r), r["Marketplace"], key)
        if key not in out or (row[0] is not None and (out[key][0] is None or row[0] < out[key][0])):
            out[key] = row
    return out


def card_key(r):
    """What tells one card from another: its TCGdex id and language, or its
    set, language and number when TCGdex doesn't have it."""
    return "|".join([r["TCGdex Card ID"], r["Language"]] if r["TCGdex Card ID"] else
                    ["", r["Language"], r["Set Name"], r["Card Number"]])


def owned_rows(cards, export):
    """{(card key, finish): copies}. The copies are distribution_cards.csv's;
    they're split by finish when the export's rows for the card add up to
    the same number, else they're filed under ""."""
    finishes = {}
    for r in export:
        key = (r["Set Name"], r["Language"], normalize_number(r["Card Number"]))
        by_finish = finishes.setdefault(key, {})
        finish = r["Material/Finish"] or ""
        by_finish[finish] = by_finish.get(finish, 0) + int(float(r["Quantity"] or 1))
    out = {}
    for r in cards:
        copies = int(r["Copies"])
        split = finishes.get((r["Set Name"], r["Language"], normalize_number(r["Card Number"])), {})
        if sum(split.values()) != copies:
            split = {"": copies}
        for finish, n in split.items():
            out[card_key(r), finish] = out.get((card_key(r), finish), 0) + n
    return out


def save_cards(db, rows):
    """Add or update the cards in `rows`; {card key: cards.id}."""
    for r in rows:
        db.execute("INSERT INTO cards (key, card_id, language, set_name, set_id, number, name, name_en) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (key) DO UPDATE SET "
                   "set_name = excluded.set_name, set_id = excluded.set_id, name = excluded.name, "
                   "name_en = CASE excluded.name_en WHEN '' THEN name_en ELSE excluded.name_en END",
                   (card_key(r), r["TCGdex Card ID"], r["Language"], r["Set Name"], r["TCGdex Set"],
                    r["Card Number"], r["Card Name"], r.get("English Name") or ""))
    return dict(db.execute("SELECT key, id FROM cards"))


def record(folder, db_path):
    """Copy the CSVs in `folder` into the database, all or nothing. Returns
    (date, prices, copies owned), or None if there are no prices to record."""
    dates = {name: written_on(os.path.join(folder, name)) for name in PRICE_FILES}
    date = max((d for d in dates.values() if d), default=None)
    # A file the last search didn't get to write still has an older night's prices.
    rows = [r for name in PRICE_FILES if dates[name] == date for r in read_csv(os.path.join(folder, name))] \
        if date else []
    rate = euro_rate(rows)
    prices = price_rows(rows, rate)
    if not prices:
        return None
    cards = read_csv(os.path.join(folder, DISTRIBUTION_CARDS_NAME))
    owned = owned_rows(cards, read_csv(os.path.join(folder, EXPORT_NAME)))
    db = sqlite3.connect(db_path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        with db:
            ids = save_cards(db, [*rows, *cards])
            db.execute("DELETE FROM nights WHERE date = ?", (date,))
            db.execute("INSERT INTO nights VALUES (?, ?, ?)",
                       (date, datetime.datetime.now().isoformat(timespec="seconds"),
                        None if rate is None else round(float(rate), 5)))
            db.executemany("INSERT INTO prices VALUES (?, ?, ?, ?, ?, ?, ?)",
                           [(date, ids[key], source, print_, *row)
                            for (key, source, print_), row in prices.items()])
            db.executemany("INSERT INTO owned VALUES (?, ?, ?, ?)",
                           [(date, ids[key], finish, n) for (key, finish), n in owned.items()])
    finally:
        db.close()
    return date, len(prices), sum(owned.values())


def main(argv=None):
    p = argparse.ArgumentParser(description="Save tonight's prices and what you own to value_history.db.")
    p.add_argument("--data", default=DATA_DIR, metavar="FOLDER",
                   help="Folder with the CSVs (default: %(default)s).")
    p.add_argument("--db", metavar="FILE", help=f"The database (default: {DB_NAME} in --data).")
    args = p.parse_args(argv)
    db_path = args.db or os.path.join(args.data, DB_NAME)
    done = record(args.data, db_path)
    if done is None:
        print(f"No prices in {args.data} to record.")
        return 1
    date, prices, copies = done
    print(f"Recorded {prices} price(s) and {copies} card(s) owned for {date} in {db_path}")
    if date != datetime.date.today().isoformat():
        print(f"The newest prices are from {date}, so there's nothing for today.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
