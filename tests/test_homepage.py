import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import homepage  # noqa: E402
from binder_page import write_binder_html  # noqa: E402

CARD = ["Set Name", "TCGdex Set", "Language", "Card Number", "Card Name", "TCGdex Card ID"]
PRICED = CARD + ["Marketplace", "Price (GBP)"]


def write(folder, name, header, rows):
    with open(os.path.join(folder, name), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


class HomepageTests(unittest.TestCase):
    def page(self, folder, pages=("missing_cards.html", "price_table.html", "spares.html")):
        out = os.path.join(folder, "index.html")
        homepage.write_homepage(list(pages), out, folder)
        with open(out, encoding="utf-8") as f:
            return f.read()

    def test_tiles_with_numbers_and_pictures(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, "missing_cards.csv", CARD, [
                ["Abyss Eye", "M5", "Japanese", "115", "a", "M5-115"],
                ["Abyss Eye", "M5", "Japanese", "116", "b", "M5-116"],
                ["Inferno X", "M2", "Japanese", "100", "c", "M2-100"]])
            write(d, "price_guide.csv", PRICED, [
                ["Abyss Eye", "M5", "Japanese", "115", "a", "M5-115", "pulseapi", "20.00"],
                ["Inferno X", "M2", "Japanese", "100", "c", "M2-100", "pulseapi", "51.00"],
                ["Inferno X", "M2", "Japanese", "100", "c", "M2-100", "cardmarket", "99"]])
            write(d, "offers.csv", PRICED, [
                ["Abyss Eye", "M5", "Japanese", "115", "a", "M5-115", "japan2uk", "25"],
                ["Abyss Eye", "M5", "Japanese", "115", "a", "M5-115", "cardcargo", "24"]])
            os.mkdir(os.path.join(d, "pages"))
            with open(os.path.join(d, "pages", "missing_cards.html"), "w", encoding="utf-8") as f:
                f.write('<li class="card" data-id="M5-115"><a class="pic" href="L"><img data-src="p115">'
                        '<li class="card ordered" data-id="M2-100"><a class="pic" href="L"><img data-src="p100">')
            page = self.page(d, ("missing_cards.html", "price_table.html"))
        self.assertIn('<a class="tile" href="missing_cards.html"', page)
        self.assertIn("<b>3</b><span>cards missing</span>", page)
        # Pulse prices only, not Cardmarket's.
        self.assertIn("in 2 set(s) · about £71 at Pulse prices", page)
        # Most valuable first, and only cards with a picture.
        self.assertIn('<img src="p100" alt="" onerror="this.className=\'broken\'">'
                      '<img src="p115"', page)
        self.assertIn("<b>1</b><span>missing cards in stock</span>", page)
        self.assertIn("2 listing(s) from 2 shop(s)", page)
        self.assertNotIn("spares.html", page)

    def test_cards_with_no_real_picture_are_left_out_of_the_fan(self):
        with tempfile.TemporaryDirectory() as d:
            write(d, "missing_cards.csv", CARD, [["30th", "M6a", "Japanese", "R", "Mew", "M6a-R"],
                                                 ["30th", "M6a", "Japanese", "1", "a", "M6a-001"]])
            os.mkdir(os.path.join(d, "pages"))
            with open(os.path.join(d, "pages", "missing_cards.html"), "w", encoding="utf-8") as f:
                f.write('<li class="card" data-id="M6a-R"><a class="pic" href="L"><img data-src="back">'
                        '<li class="card" data-id="M6a-001"><a class="pic" href="L"><img data-src="p1">')
            page = self.page(d, ("missing_cards.html",))
        self.assertIn("<b>2</b>", page)
        self.assertIn('src="p1"', page)
        self.assertNotIn('src="back"', page)

    def test_binder_tile_has_owned_cards_and_a_fan_of_binders(self):
        cards = [{"n": "001", "a": "a", "d": "M5-001", "o": 1, "i": "p1"},
                 {"n": "002", "a": "b", "d": "M5-002", "o": 1, "i": "p2", "k": 1},
                 {"n": "003", "a": "c", "d": "M5-003", "i": "p3"},
                 {"n": "G", "a": "energy", "d": "M5-G", "i": "pG"}]
        meta = {"name": "Abyss Eye", "code": "M5", "lang": "JP", "series": "Mega",
                "released": "2026-05-22", "logo": None, "cards": cards}
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "pages"))
            # The variants binder is the same cards again, so isn't counted.
            write_binder_html([{**meta, "key": "M5-Japanese"},
                               {**meta, "key": "M5-Japanese-variants"},
                               {**meta, "key": "M7-Japanese", "name": "Aura Seeker", "cards": [],
                                "released": "2026-11-27", "logo": "L7"}],
                              os.path.join(d, "pages", "binder.html"))
            write(d, "binder_prices.csv", PRICED, [
                ["Abyss Eye", "M5", "Japanese", "001", "a", "M5-001", "pulseapi", "2.00"],
                ["Abyss Eye", "M5", "Japanese", "002", "b", "M5-002", "pulseapi", "5.00"],
                ["Abyss Eye", "M5", "Japanese", "003", "c", "M5-003", "pulseapi", "90.00"]])
            page = self.page(d, ("binder.html",))
        self.assertIn("<b>2</b><span>cards in binders</span>", page)
        self.assertIn("of 4 in 2 set(s) · worth £7 at Pulse prices", page)
        # The next-to-last numbered card on the cover; no logo, so its name.
        # The newest set goes second, the middle of the fan.
        self.assertIn('<div class="fan"><div class="cover"><img class="art" src="p2/medium" alt="" '
                      'onerror="this.remove()"><div class="name">Abyss Eye</div></div>'
                      '<div class="cover"><div class="name"><img class="logo" src="L7"', page)

    def test_a_page_with_no_files_still_gets_its_tile(self):
        with tempfile.TemporaryDirectory() as d:
            page = self.page(d, ("spares.html",))
        self.assertIn('<a class="tile" href="spares.html"', page)
        self.assertNotIn('class="big"', page)


if __name__ == "__main__":
    unittest.main()
