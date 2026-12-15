import csv
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import distribution_page  # noqa: E402
import homepage  # noqa: E402
import missing_cards  # noqa: E402
import price_search  # noqa: E402
from rarity import NO_RARITY, matched_rarity, rarity_column  # noqa: E402

HEADER = ["Product Name", "Set Name", "Card Number", "Language", "Quantity", "Rarity",
          "Material/Finish"]


def result(**kw):
    return {"set_name": "MEGA Dream ex", "language": "Japanese", "set_id": "M2a",
            "tcgdex_lang": "ja", "released": "2025-11-28", "cards": [], **kw}


class RarityColumnTests(unittest.TestCase):
    def test_codes_and_names_share_columns(self):
        self.assertEqual(rarity_column("DR", None, True), "RR")
        self.assertEqual(rarity_column("", "Double rare", True), "RR")
        self.assertEqual(rarity_column("", "Illustration rare", True), "AR")
        self.assertEqual(rarity_column("", "Illustration rare", False), "IR")
        self.assertEqual(rarity_column("", "Mega Hyper Rare", True, "M2a"), "MUR")
        # RareCandy's RR on an English card is a Rare Rainbow.
        self.assertEqual(rarity_column("RR", None, False), "HR")
        self.assertEqual(rarity_column("", "None", True), NO_RARITY)
        self.assertEqual(rarity_column("XYZ", None, True), "XYZ")


    def test_languages_are_matched(self):
        for ja, en in (("AR", "IR"), ("SR", "UR"), ("SAR", "SIR"), ("UR", "HR"), ("HR", "SEC"),
                       ("R", "RH"), ("MUR", "MHR"), ("C", "C"), (NO_RARITY, NO_RARITY)):
            self.assertEqual(matched_rarity(ja, "Japanese"), matched_rarity(en, "English"))
        self.assertNotEqual(matched_rarity("UR", "Japanese"), matched_rarity("UR", "English"))


class DistributionTests(unittest.TestCase):
    def write(self, folder, rows, results=()):
        export, out = os.path.join(folder, "export.csv"), os.path.join(folder, "distribution.csv")
        with open(export, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerows([HEADER, *rows])
        with patch("binder_cover._fetch_json", return_value=None), \
                patch.object(missing_cards, "resolve_set_id", return_value=None):
            missing_cards.write_distribution_csv(missing_cards.read_cards(export), results, {}, out)
        return distribution_page.read_distribution(out)

    ROWS = [["Pinsir", "MEGA Dream ex", "001", "Japanese", "2", "", "Normal"],
            ["Pinsir", "MEGA Dream ex", "001", "Japanese", "1", "", "Energy Reverse Holofoil"],
            ["Dragonite", "MEGA Dream ex", "232", "Japanese", "1", "", ""],
            ["Gengar", "MEGA Dream ex", "240", "Japanese", "1", "SAR", ""],
            ["Call Energy", "Moonlit Pursuit", "", "Japanese", "1", "", ""],
            ["Some Elite Trainer Box", "Mystery", "", "English", "1", "", ""],
            ["Thing", "Mystery", "5", "English", "1", "C", ""]]
    RESULTS = [result(cards=[{"localId": "001", "rarity": None},
                             {"localId": "232", "rarity": "Ultra Rare"}])]

    def test_counts(self):
        with tempfile.TemporaryDirectory() as d:
            rows = self.write(d, self.ROWS, self.RESULTS)
        self.assertEqual([tuple(r.values()) for r in rows], [
            # Two finishes are one card; three copies.
            ("MEGA Dream ex", "M2a", "Japanese", "2025-11-28", NO_RARITY, "1", "3"),
            ("MEGA Dream ex", "M2a", "Japanese", "2025-11-28", "SAR", "1", "1"),
            ("MEGA Dream ex", "M2a", "Japanese", "2025-11-28", "SR", "1", "1"),
            ("Moonlit Pursuit", "", "Japanese", "2007-10-26", NO_RARITY, "1", "1"),
            # The sealed box isn't a card.
            ("Mystery", "", "English", "", "C", "1", "1")])

    def test_english_only_sets_are_english(self):
        listings = {"en": [{"id": "me04", "name": "Chaos Rising"}, {"id": "go", "name": "Pokémon GO"}],
                    "ja": [{"id": "S10b", "name": "Pokémon GO"}]}
        rows = [["Weedle", "Chaos Rising", "001", "English", "1", "C", ""],
                ["Weedle", "Chaos Rising", "001", "Japanese", "2", "C", ""],
                ["Pyroar", "Chaos Rising", "015", "Japanese", "1", "DR", ""],
                ["Slaking V", "Pokémon GO", "079", "Japanese", "1", "SR", ""]]
        with tempfile.TemporaryDirectory() as d, \
                patch.object(missing_cards, "_set_listing", side_effect=lambda lang: listings[lang]):
            export = os.path.join(d, "export.csv")
            with open(export, "w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows([HEADER, *rows])
            fix = missing_cards.language_fixer({})
            self.assertEqual(missing_cards.read_cards(export, fix), {
                ("Chaos Rising", "English"): {"1": ["C", 3, "Weedle"], "15": ["DR", 1, "Pyroar"]},
                ("Pokémon GO", "Japanese"): {"79": ["SR", 1, "Slaking V"]}})
            copies = {}
            self.assertEqual(missing_cards.read_owned(export, copies=copies, language_of=fix), {
                ("Chaos Rising", "English"): {"1", "15"}, ("Pokémon GO", "Japanese"): {"79"}})
            # Copies under both languages add up, so two are spare.
            self.assertEqual(copies[("Chaos Rising", "English")][("1", None)]["raw"], 3)

    def test_page(self):
        with tempfile.TemporaryDirectory() as d:
            rows = self.write(d, self.ROWS, self.RESULTS)
            path = os.path.join(d, "pages", "distribution.html")
            self.assertEqual(distribution_page.write_distribution_html(rows, path), 3)
            with open(path, encoding="utf-8") as f:
                page = f.read()
            home = os.path.join(d, "index.html")
            homepage.write_homepage(["distribution.html"], home, d)
            with open(home, encoding="utf-8") as f:
                home = f.read()
        self.assertIn('href="distribution.html" title="Distribution" aria-current="page"', page)
        self.assertLess(page.index("<h2>Japanese"), page.index("<h2>English"))
        self.assertLess(page.index(">MEGA Dream ex <"), page.index(">Moonlit Pursuit<"))
        self.assertIn('<td class="total"><span data-copies="5" data-cards="3">5</span></td>', page)
        self.assertIn('<td class="date">Unknown</td>', page)
        self.assertIn("<b>7</b><span>cards owned</span>", home)
        self.assertIn("from 3 set(s)", home)
        self.assertIn('class="bars"', home)

    def build(self, d, **pulse):
        with open(os.path.join(d, "distribution.csv"), "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([distribution_page.COLUMNS,
                                     ["Raging Surf", "SV3a", "Japanese", "2023-09-22", "SR", "1", "2"],
                                     ["Other", "X", "Japanese", "2020-01-01", "C", "2", "2"],
                                     ["Other", "X", "Japanese", "2020-01-01", "AR", "1", "1"]])
        with open(os.path.join(d, "distribution_cards.csv"), "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([
                [*missing_cards.OUT_COLUMNS, "Rarity", "Copies", "Picture"],
                ["Raging Surf", "SV3a", "Japanese", "076", "x", "SV3a-076", "Garchomp ex", "SR", "2", "p"],
                ["Other", "X", "Japanese", "1", "a", "", "A", "C", "1", ""],
                ["Other", "X", "Japanese", "2", "b", "", "B", "C", "1", ""],
                ["Other", "X", "Japanese", "3", "c", "", "C & D", "AR", "1", "p3"]])
        with open(os.path.join(d, "distribution_sets.json"), "w", encoding="utf-8") as f:
            json.dump(pulse.get("pulse", {}), f)
        with open(os.path.join(d, "set_rarities.json"), "w", encoding="utf-8") as f:
            json.dump({"at": 0, "ja": {"SV3a": ["Common"]}, "en": {}}, f)
        distribution_page.build(d)
        with open(os.path.join(d, "pages", "distribution.html"), encoding="utf-8") as f:
            return f.read()

    def test_single_cards_and_dashes(self):
        with tempfile.TemporaryDirectory() as d:
            page = self.build(d, pulse={"Raging Surf|Japanese": {
                "rarities": ["SR"], "cards": {"76": ["garchomp-ex-076", "pic"]}}})
        self.assertIn('href="https://pulsetcg.io/card/garchomp-ex-076" target="_blank" rel="noopener" '
                      'data-name="Garchomp ex" data-no="076" data-pic="pic" data-site="PulseTCG">', page)
        # Not on PulseAPI: our own picture, and Cardmarket's search.
        self.assertIn('searchString=C+%26+D" target="_blank" rel="noopener" data-name="C &amp; D" '
                      'data-no="3" data-pic="p3" data-site="Cardmarket">', page)
        self.assertEqual(page.count('class="one"'), 2)  # not Other's two commons
        # Raging Surf has no ARs; it does have commons, says TCGdex. Other isn't known.
        self.assertIn('title="Raging Surf has no AR cards">-</td>', page)
        self.assertEqual(page.count('<td class="none"'), 1)

    def test_pulse_sets_are_read_when_due(self):
        class Pulse:
            reads = 0

            def find_set(self, cards, ctx):
                if cards[0].set_name == "Other":
                    raise RuntimeError("down")
                return "sv3a_jp", None

            def set_cards(self, *_):
                Pulse.reads += 1
                def hit(slug, rarity, name="Garchomp ex", set_name="Raging Surf", **kw):
                    return {"slug": slug, "rarity": rarity, "card_name": name,
                            "set_name": set_name, **kw}
                return {"76": [hit("other", "Super Rare", "Dark Gyarados"),
                               hit("r", "Super Rare", material="Reverse Holo"),
                               hit("h", "Super Rare", material="Holo", image_url="pic")],
                        "1": [hit("c", "\u2014"), hit("p", "Art Rare", promo_info="Stamp"),
                              hit("t", "Common", set_name="Topps The First Movie")]}

        class Ctx:
            def log(self, _):
                pass

        with tempfile.TemporaryDirectory() as d:
            self.build(d)
            groups = price_search.load_missing(os.path.join(d, "distribution_cards.csv"))
            day = 86400
            now = 1_790_000_000
            self.assertEqual(distribution_page.read_pulse_sets(Pulse(), Ctx(), groups, d, now), (1, 1))
            with open(os.path.join(d, "distribution_sets.json"), encoding="utf-8") as f:
                [got] = json.load(f).values()
            # The plain print, and a stamped promo's rarity isn't the set's.
            self.assertEqual((got["rarities"], got["cards"]), (["SR"], {"76": ["h", "pic"]}))
            distribution_page.read_pulse_sets(Pulse(), Ctx(), groups, d, now + 29 * day)
            self.assertEqual(Pulse.reads, 1)
            distribution_page.read_pulse_sets(Pulse(), Ctx(), groups, d, now + 31 * day)
            self.assertEqual(Pulse.reads, 2)

    def test_set_rarities(self):
        def fetch(url):
            if url.endswith("/rarities"):
                return ["Promo"] if "/ja/" in url else []
            return [{"id": "M-P-001"}, {"id": "M-P-002"}]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.json")
            with patch("binder_cover._fetch_json", side_effect=fetch) as fetched:
                missing_cards.set_rarities(path)
                missing_cards.set_rarities(path)  # kept for a week
            self.assertEqual(fetched.call_count, 3)
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["ja"], {"M-P": ["Promo"]})

    def test_order(self):
        def row(name, released):
            return dict(zip(distribution_page.COLUMNS, [name, "", "Japanese", released, "C", "1", "1"]))
        _, sets = distribution_page.table(
            [row("Undated", ""), row("Old", "2000-02-04"), row("New", "2026-11-27")])
        self.assertEqual([s["name"] for s in sets], ["New", "Old", "Undated"])


if __name__ == "__main__":
    unittest.main()
