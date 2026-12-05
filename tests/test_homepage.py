import csv
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import homepage  # noqa: E402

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

    def test_a_page_with_no_files_still_gets_its_tile(self):
        with tempfile.TemporaryDirectory() as d:
            page = self.page(d, ("spares.html",))
        self.assertIn('<a class="tile" href="spares.html"', page)
        self.assertNotIn('class="big"', page)


if __name__ == "__main__":
    unittest.main()
