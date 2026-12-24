"""value_history.py: a night's CSVs into the database."""
import csv
import datetime
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import value_history  # noqa: E402

CARD = ["Set Name", "TCGdex Set", "Language", "Card Number", "Card Name", "TCGdex Card ID"]
PRICE = [*CARD, "Marketplace", "Price (GBP)", "Listed Price", "Listed Currency", "Listing Title"]
OWNED = [*CARD, "English Name", "Copies"]
EXPORT = ["Set Name", "Language", "Card Number", "Material/Finish", "Quantity", "Purchase Price"]
WURMPLE = ["MEGA Dream ex", "M2a", "Japanese", "004", "ケムッソ", "M2a-004"]
MEWTWO = ["30th Celebration", "M6a", "Japanese", "134", "ミュウツーex", "M6a-134"]
VUNION = ["25th Anniversary Collection", "", "Japanese", "25", "Pikachu V-UNION", ""]


def cardmarket(card, gbp, eur, trend):
    return [*card, "cardmarket", gbp, eur, "EUR", f"Cheapest copy on Cardmarket (any language or condition); {trend}"]


def pulse(card, gbp, title, note="UK market price"):
    return [*card, "pulseapi", gbp, gbp, "GBP", f"{note}: {title}"]


class ValueHistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.db = os.path.join(self.dir, "value_history.db")
        self.write("binder_prices.csv", PRICE, [
            cardmarket(WURMPLE, "0.02", "0.02", "trend EUR 0.30"),
            pulse(WURMPLE, "1.42", "Wurmple 004/193 (MEGA Dream ex)"),
            pulse(WURMPLE, "1.68", "Wurmple 004/193 (MEGA Dream ex) Energy Reverse Holo"),
            cardmarket(MEWTWO, "8.00", "10.00", "trend EUR 20.00")])
        self.write("spare_prices.csv", PRICE, [pulse(WURMPLE, "1.42", "Wurmple 004/193 (MEGA Dream ex)")])
        self.write("price_guide.csv", PRICE, [
            pulse(MEWTWO, "20.46", "Mewtwo ex 134/103 (30th Celebration) Holo",
                  "UK market price last seen 20 Dec (none sent today)")])
        self.write("distribution_cards.csv", OWNED, [[*WURMPLE, "Wurmple", "3"], [*VUNION, "Pikachu V-UNION", "1"]])
        self.write("rarecandy_export.csv", EXPORT, [
            ["MEGA Dream ex", "Japanese", "004", "Normal", "2", "99"],
            ["MEGA Dream ex", "Japanese", "004", "Love Ball Reverse Holofoil", "1", "99"]])

    def write(self, name, columns, rows, days_old=0):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([columns, *rows])
        self.age(name, days_old)

    def age(self, name, days):
        if not os.path.exists(os.path.join(self.dir, name)):
            return
        when = (datetime.datetime.now() - datetime.timedelta(days=days)).timestamp()
        os.utime(os.path.join(self.dir, name), (when, when))

    def run_it(self):
        with open(os.devnull, "w") as quiet:
            stdout, sys.stdout = sys.stdout, quiet
            try:
                return value_history.main(["--data", self.dir])
            finally:
                sys.stdout = stdout

    def query(self, sql):
        db = sqlite3.connect(self.db)
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    def test_prices(self):
        self.assertEqual(self.run_it(), 0)
        rows = self.query("SELECT card_id, source, print, price, low, seen FROM prices "
                          "JOIN cards ON cards.id = card ORDER BY 1, 2, 3")
        self.assertEqual(rows, [
            # EUR 0.30 at the dearest price's rate (0.8), not 0.02/0.02.
            ("M2a-004", "cardmarket", "", 24, 2, 1),
            ("M2a-004", "pulseapi", "", 142, None, 1),
            ("M2a-004", "pulseapi", "Energy Reverse Holo", 168, None, 1),
            ("M6a-134", "cardmarket", "", 1600, 800, 1),
            ("M6a-134", "pulseapi", "Holo", 2046, None, 0)])
        self.assertEqual(self.query("SELECT gbp_per_eur FROM nights"), [(0.8,)])

    def test_every_print_of_the_cards_owned(self):
        self.write("owned_prices.csv", PRICE, [
            cardmarket(WURMPLE, "0.50", "0.60", "trend EUR 1.00; print: Love Ball Reverse Holo"),
            pulse(VUNION, "3.00", "Pikachu V-UNION 025/028 (25th Anniversary Collection) Holo")])
        self.run_it()
        self.assertEqual(self.query("SELECT print, price, low FROM prices WHERE source = 'cardmarket' "
                                    "AND print != ''"), [("Love Ball Reverse Holo", 80, 50)])
        self.assertEqual(self.query("SELECT price FROM prices JOIN owned USING (date, card) "
                                    "JOIN cards ON cards.id = card WHERE card_id = ''"), [(300,)])

    def test_owned_by_finish_where_the_export_agrees(self):
        self.run_it()
        sql = "SELECT name, finish, copies FROM owned JOIN cards ON cards.id = card ORDER BY 1, 2"
        self.assertEqual(self.query(sql), [("Pikachu V-UNION", "", 1), ("ケムッソ", "Love Ball Reverse Holofoil", 1),
                                           ("ケムッソ", "Normal", 2)])
        self.write("distribution_cards.csv", OWNED, [[*WURMPLE, "Wurmple", "4"]])
        self.run_it()
        self.assertEqual(self.query(sql), [("ケムッソ", "", 4)])

    def test_recording_a_night_again_replaces_it(self):
        self.run_it()
        self.run_it()
        self.assertEqual(self.query("SELECT COUNT(*) FROM prices"), [(5,)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM nights"), [(1,)])

    def test_each_night_is_kept(self):
        for name in value_history.PRICE_FILES:
            self.age(name, 1)
        self.assertEqual(self.run_it(), 1)  # yesterday's prices, filed under yesterday
        for name in value_history.PRICE_FILES:
            self.age(name, 0)
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.query("SELECT date, COUNT(*) FROM prices GROUP BY date ORDER BY date"),
                         [((datetime.date.today() - datetime.timedelta(days=d)).isoformat(), 5) for d in (1, 0)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM cards"), [(3,)])

    def test_a_file_left_from_an_earlier_night_is_not_filed_under_today(self):
        self.age("price_guide.csv", 1)
        self.assertEqual(self.run_it(), 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM prices WHERE seen = 0"), [(0,)])

    def test_no_prices(self):
        for name in value_history.PRICE_FILES:
            if os.path.exists(os.path.join(self.dir, name)):
                os.remove(os.path.join(self.dir, name))
        self.assertEqual(self.run_it(), 1)
        self.assertFalse(os.path.exists(self.db))


if __name__ == "__main__":
    unittest.main()
