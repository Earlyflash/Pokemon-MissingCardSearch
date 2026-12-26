"""
Check a Cardmarket basket for duplicates before paying
------------------------------------------------------
Paste the cards from a Cardmarket basket or order page and it says, for each
one, whether you need it, already own it, already have it on order, or have
it in the basket twice:

  python basket_check.py              (paste, then Ctrl-D on a line of its own)
  python basket_check.py basket.txt

It reads lines such as "1x  N's Vanillish (xm2a 038)", with the seller's note
and the price on the lines below. An "x" in front of the set code is
Cardmarket's "Additionals" expansion: reverse holos. For MEGA Dream ex those
come in two patterns, Energy (V.1) and a ball (V.2). The pattern is taken
from the seller's note when it gives one; when it doesn't, the card is only
called needed if you need both.

It works offline from the files the nightly run leaves in ~/PokemonData:
rarecandy_export.csv (what you own), distribution_cards.csv (which set code
each of those sets has) and ordered.txt (what's on order). Cards scanned
since that export aren't known about.
"""
import argparse
import csv
import datetime
import json
import os
import re
import sys
from collections import Counter, defaultdict

from data_dir import DATA_DIR
from marketplaces.base import FINISH_BALL, FINISH_ENERGY, FINISH_NORMAL, finish_key
from marketplaces.deckdhq import normalize_number, normalize_text
from ordered import EITHER_PRINTS, FIELD_SEP, FINISH_EITHER, parse_line

NEEDED, OWNED, ON_ORDER, TWICE, CHECK = "NEEDED", "OWNED", "ON ORDER", "TWICE", "CHECK"
# Sets whose reverse holo patterns the collection records.
PATTERN_SETS = ("m2a",)
PATTERN_NAMES = {FINISH_ENERGY: "Energy (V.1)", FINISH_BALL: "ball (V.2)"}
SET_MAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "set_map.json")

_CARD = re.compile(r"^\s*(?:(\d+)\s*x\s+)?(\S.*?)\s*\(([A-Za-z0-9.&-]+)\s+([A-Za-z]*\d+[A-Za-z]*)\)", re.IGNORECASE)
_QUANTITY = re.compile(r"^\s*\d+\s*x\s+\S", re.IGNORECASE)
_PRICE = re.compile(r"(?:£\s*(\d+[.,]\d\d)|(\d+[.,]\d\d)\s*(?:GBP|£))")
_BALL = re.compile(r"\bball\b|\brocket\b|\(r\)|\bv\.?2\b", re.IGNORECASE)
# Sellers name the Energy pattern by the Energy's type too ("dragon").
_ENERGY = re.compile(r"\benergy\b|\bv\.?1\b|\b(?:grass|fire|water|lightning|psychic|fighting|darkness|metal|"
                     r"dragon|colou?rless)\b|\bnormal type\b", re.IGNORECASE)


def pattern_of(note):
    """FINISH_ENERGY or FINISH_BALL from a seller's note, or None when it
    names neither, or both."""
    ball, energy = bool(_BALL.search(note)), bool(_ENERGY.search(note))
    return None if ball == energy else FINISH_BALL if ball else FINISH_ENERGY


def parse_basket(text):
    """([{"quantity", "name", "code", "number", "note", "price"}], [lines
    that look like a card but give no set code and number])."""
    cards, unread = [], []
    for line in text.splitlines():
        m = _CARD.match(line)
        if m:
            cards.append({"quantity": int(m.group(1) or 1), "name": m.group(2).strip(), "code": m.group(3),
                          "number": m.group(4), "note": "", "price": None})
            line = line[m.end():]
        elif _QUANTITY.match(line):
            unread.append(line.strip())
            continue
        if not cards:
            continue
        price = _PRICE.search(line)
        if price and cards[-1]["price"] is None:
            cards[-1]["price"] = float((price.group(1) or price.group(2)).replace(",", "."))
            line = line[:price.start()] + line[price.end():]
        if line.strip():
            cards[-1]["note"] += " " + line.strip()
    return cards, unread


def _rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Collection:
    """What's owned and on order."""

    def __init__(self, folder, set_map_path=SET_MAP):
        self.export = os.path.join(folder, "rarecandy_export.csv")
        with open(set_map_path, encoding="utf-8") as f:
            set_map = json.load(f)
        self.codes = {code.lower() for sets in set_map.values() for code in sets.values()}
        ids, by_name = {}, {}
        for r in _rows(os.path.join(folder, "distribution_cards.csv")):
            if r["TCGdex Set"]:
                ids[(r["Set Name"], r["Language"])] = by_name[r["Set Name"]] = r["TCGdex Set"].lower()
        self.codes |= set(by_name.values())
        self.owned = Counter()            # (set code, number, finish)
        self.by_number = defaultdict(list)  # number: [(name, set name, set code)]
        for r in _rows(self.export):
            set_name, number = r["Set Name"].strip(), normalize_number(r["Card Number"])
            if not number:
                continue
            language = r["Language"].strip() or "English"
            code = ids.get((set_name, language)) or by_name.get(set_name)
            self.by_number[number].append((normalize_text(r["Product Name"]), set_name, code))
            if code:
                finish = finish_key(r.get("Material/Finish")) or FINISH_NORMAL
                self.owned[(code, number, finish)] += int(float(r.get("Quantity") or 1))
        self.ordered = defaultdict(list)  # (set code, number, finish): [shop]
        self.ordered_names = []           # (name, shop) of lines with no card id
        path = os.path.join(folder, "ordered.txt")
        lines = open(path, encoding="utf-8-sig").read().splitlines() if os.path.exists(path) else []
        for line in lines:
            parsed = parse_line(line)
            if not parsed:
                continue
            fields = [f.strip() for f in line.split(FIELD_SEP.strip())]
            shop = fields[2] if len(fields) > 2 and fields[2] else "an order"
            shop += "".join(f" ({f[7:]})" for f in fields[3:] if f.startswith("seller "))
            if parsed[0]:
                card_id, _, finish = parsed[0].partition(" ")
                code, _, number = card_id.rpartition("-")
                self.ordered[(code, normalize_number(number), finish or FINISH_NORMAL)].append(shop)
                self.codes.add(code)
            else:
                self.ordered_names.append((normalize_text(parsed[2].split(" (")[0]), shop))

    def set_code(self, code):
        """(set code, whether it's the set's reverse holos), the code None
        when it isn't one that's known."""
        code = code.lower()
        if code in self.codes:
            return code, False
        if code.startswith("x") and code[1:] in self.codes:
            return code[1:], True
        return None, False


def check(cards, collection):
    """[(card, verdict, why)], one per copy. Copies count towards later ones."""
    basket, out = Counter(), []
    for card in cards:
        for _ in range(card["quantity"]):
            out.append((card, *_check_one(card, collection, basket)))
    return out


def _check_one(card, col, basket):
    number = normalize_number(card["number"])
    code, reverse = col.set_code(card["code"])
    name = normalize_text(card["name"])
    if not code:
        key = (card["code"].lower(), number, FINISH_NORMAL)
        basket[key] += 1
        if basket[key] > 1:
            return TWICE, "already in this basket"
        same = sorted({s for n, s, _ in col.by_number[number] if n == name})
        if same:
            return CHECK, f"you own a {card['name']} #{card['number']} from {', '.join(same)}: is it the same set?"
        return CHECK, f"I don't know the set code {card['code']}, so look it up in your collection"
    if reverse and code in PATTERN_SETS:
        finish = pattern_of(card["note"])
        verdict = _known(code, number, finish, col, basket) if finish else _unknown(code, number, col, basket)
        basket[(code, number, finish or FINISH_EITHER)] += 1
    else:
        # Other sets' reverse holos aren't told apart in the collection.
        key = (code, number, FINISH_NORMAL)
        in_basket = (code, number, "reverse" if reverse else FINISH_NORMAL)
        verdict = _known(*key, col, Counter({key: basket[in_basket]}))
        basket[in_basket] += 1
        if reverse and verdict[0] in (OWNED, ON_ORDER):
            verdict = CHECK, f"{verdict[1]}, but it may not be the reverse holo"
    if verdict[0] == NEEDED:
        # A set with no code in the collection can't be ruled out by code.
        same = sorted({s for n, s, c in col.by_number[number] if n == name and not c})
        if same:
            return CHECK, f"you own a {card['name']} #{card['number']} from {', '.join(same)}: is it the same set?"
        shops = [shop for n, shop in col.ordered_names if n == name]
        if shops:
            return CHECK, f"a {card['name']} is on order from {', '.join(shops)} with no card number: is it this one?"
    return verdict


def _known(code, number, finish, col, basket):
    """Verdict on a card whose print is known."""
    key = (code, number, finish)
    label = f"the {PATTERN_NAMES[finish]} one" if finish in PATTERN_NAMES else "it"
    if col.owned[key]:
        return OWNED, f"you have {label}" + (f" x{col.owned[key]}" if col.owned[key] > 1 else "")
    if col.ordered.get(key):
        return ON_ORDER, f"{label} is on order from {', '.join(col.ordered[key])}"
    if basket[key]:
        return TWICE, f"{label} is already in this basket"
    if finish in EITHER_PRINTS:
        maybe = [*col.ordered.get((code, number, FINISH_EITHER), ()),
                 *["this basket"] * basket[(code, number, FINISH_EITHER)]]
        if maybe:
            return CHECK, f"one of unknown pattern is coming from {', '.join(maybe)}, which may be this one"
        return NEEDED, label
    return NEEDED, ""


def _unknown(code, number, col, basket):
    """Verdict on a reverse holo whose pattern the seller doesn't say."""
    free, taken = [], []
    for finish in EITHER_PRINTS:
        key = (code, number, finish)
        verdict, why = _known(*key, col, Counter({key: basket[key]}))
        if verdict in (OWNED, ON_ORDER, TWICE):
            taken.append((verdict, why))
        else:
            free.append(finish)
    if not free:
        return (OWNED if all(v == OWNED for v, _ in taken) else ON_ORDER), "; ".join(why for _, why in taken)
    maybe = [*col.ordered.get((code, number, FINISH_EITHER), ()),
             *["this basket"] * basket[(code, number, FINISH_EITHER)]]
    if maybe:
        return CHECK, f"one of unknown pattern is already coming from {', '.join(maybe)}"
    if len(free) == 1:
        return CHECK, f"only the {PATTERN_NAMES[free[0]]} one is needed, and the seller doesn't say which this is"
    return NEEDED, "either pattern"


def report(results, unread):
    """The lines to print, the ones to look at first."""
    lines = []
    for wanted, title in ((OWNED, "You already own"), (ON_ORDER, "Already on order"), (TWICE, "In the basket twice"),
                          (CHECK, "Check before buying"), (NEEDED, "Needed")):
        rows = [r for r in results if r[1] == wanted]
        if not rows:
            continue
        prices = [r[0]["price"] for r in rows]
        total = sum(p for p in prices if p is not None)
        lines.append(f"{title}: {len(rows)}" + (f" (£{total:.2f})" if any(p is not None for p in prices) else ""))
        for card, _, why in rows:
            lines.append(f"  {card['name']} ({card['code']} {card['number']})" + (f" - {why}" if why else ""))
        lines.append("")
    if unread:
        lines.append(f"Not checked, as there's no set code and number on the line: {len(unread)}")
        lines += [f"  {line}" for line in unread]
        lines.append("")
    return lines


def main(argv=None):
    p = argparse.ArgumentParser(description="Check a pasted Cardmarket basket for cards you own or have on order.")
    p.add_argument("basket", nargs="?", help="File holding the pasted basket (default: paste it in).")
    p.add_argument("--data", default=DATA_DIR, metavar="FOLDER", help="Your data folder (default ~/PokemonData).")
    args = p.parse_args(argv)
    if args.basket:
        with open(args.basket, encoding="utf-8-sig") as f:
            text = f.read()
    else:
        if sys.stdin.isatty():
            print("Paste the basket, then press Ctrl-D on a line of its own:")
        text = sys.stdin.read()
    cards, unread = parse_basket(text)
    if not cards and not unread:
        sys.exit("No cards found: each needs a line such as \"1x  Aipom (sv4M 075)\".")
    try:
        collection = Collection(args.data)
    except FileNotFoundError as e:
        sys.exit(f"{e.filename} isn't there: run missing_cards.py first.")
    print("\n" + "\n".join(report(check(cards, collection), unread)))
    exported = datetime.datetime.fromtimestamp(os.path.getmtime(collection.export))
    print(f"Collection as of {exported:%Y-%m-%d %H:%M}; anything scanned since isn't counted.")


if __name__ == "__main__":
    main()
