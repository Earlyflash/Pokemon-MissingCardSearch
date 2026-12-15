import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import binder_page  # noqa: E402
import missing_cards  # noqa: E402


def card(n, name, image=None):
    c = {"id": f"M2a-{n}", "localId": n, "name": name}
    if image:
        c["image"] = image
    return c


def result(**extra):
    cards = [card("001", "カイロス"), card("003", "メガヤンマex"), card("004", "ケムッソ"),
             card("194", "アゲハント")]
    r = {"set_name": "MEGA Dream ex", "language": "Japanese", "set_id": "M2a",
         "tcgdex_lang": "ja", "series": "Mega Evolution", "released": "2025-11-28",
         "cards": cards, "owned_numbers": {"1", "3"}, "official": 193, "spares": [],
         "variants": {}, "owned_finishes": {}}
    r.update(extra)
    return r


VARIANTS = [("normal", "Normal", None), ("energy", "Energy Reverse Holo", None),
            ("ball", "Love Ball Reverse Holo", None)]


class BinderDataTests(unittest.TestCase):
    def test_number_order_with_owned_ordered_secret_and_spares(self):
        spare = {**card("001", "カイロス"), "spares": 2, "finish": None}
        b, = missing_cards.binder_data([result(spares=[spare])], {"m2a-004": ["Cardmarket"]})
        self.assertEqual(b["key"], "M2a-Japanese")
        self.assertEqual((b["code"], b["lang"], b["series"]), ("M2a", "JP", "Mega Evolution"))
        self.assertEqual(b["logo"], f"{missing_cards.SCRYDEX_IMAGES}/m2a_ja-logo/logo")
        cs = b["cards"]
        self.assertEqual([c["n"] for c in cs], ["001", "003", "004", "194"])
        self.assertEqual([c.get("o") for c in cs], [1, 1, None, None])
        self.assertEqual(cs[0]["x"], 2)
        self.assertEqual(cs[2]["r"], ["Cardmarket"])
        # Missing cards carry their id, for their price; owned ones don't.
        self.assertEqual((cs[2]["d"], cs[3]["d"]), ("M2a-004", "M2a-194"))
        self.assertEqual(cs[0]["d"], "M2a-001")
        self.assertNotIn("r", cs[3])
        self.assertEqual([c.get("s") for c in cs], [None, None, None, 1])
        # Japanese cards' pictures are scrydex's.
        self.assertEqual((cs[0]["i"], cs[0]["k"]),
                         (f"{missing_cards.SCRYDEX_IMAGES}/m2a_ja-1", 1))

    def test_tcgdex_pictures_and_logo(self):
        r = result(tcgdex_lang="en", logo="https://assets.tcgdex.net/en/me/me01/logo",
                   cards=[card("001", "A", image="https://assets.tcgdex.net/ja/M/M2a/001")])
        self.assertEqual(missing_cards.binder_data([r])[0]["logo"],
                         "https://assets.tcgdex.net/en/me/me01/logo.webp")
        c, = missing_cards.binder_data([r])[0]["cards"]
        self.assertEqual((c["i"], c.get("k")), ("https://assets.tcgdex.net/ja/M/M2a/001", None))

    def test_variants_binder_order(self):
        r = result(variants={"M2a-001": VARIANTS, "M2a-004": VARIANTS},
                   owned_finishes={"1": {"normal", "energy"}, "3": {None}, "4": set()})
        plain, variants = missing_cards.binder_data([r])
        self.assertEqual(len(plain["cards"]), 4)
        self.assertEqual(variants["key"], "M2a-Japanese-variants")
        self.assertEqual(variants["name"], "MEGA Dream ex (with variants)")
        # Main numbering's non-ex cards with their reverses, then its ex
        # cards, then the cards past the printed count.
        self.assertEqual([(c["n"], c.get("v"), c.get("o")) for c in variants["cards"]], [
            ("001", None, 1), ("001", "Energy reverse", 1), ("001", "Love Ball reverse", None),
            ("004", None, None), ("004", "Energy reverse", None), ("004", "Love Ball reverse", None),
            ("003", None, 1),
            ("194", None, None)])
        # The ex cards start a page of their own.
        self.assertEqual([c["n"] for c in variants["cards"] if c.get("b")], ["003"])
        self.assertNotIn("b", plain["cards"][1])

    def test_reverse_holos_use_their_own_pictures(self):
        r = result(variants={"M2a-001": VARIANTS}, owned_finishes={"1": {"normal", "energy"}})
        _, variants = missing_cards.binder_data([r], reverse_pictures={"M2a|Japanese": {
            "1 energy": ["https://p/e.webp?v=1", "Energy Reverse Holo"],
            "1 ball": ["https://p/r.webp?v=1", "Rocket Reverse Holo"]}})
        normal, energy, ball = variants["cards"][:3]
        self.assertEqual((normal["i"], normal["k"]), (f"{missing_cards.SCRYDEX_IMAGES}/m2a_ja-1", 1))
        self.assertEqual((energy["i"], energy["k"]), ("https://p/e.webp?v=1", 2))
        self.assertEqual(binder_page.PICTURE_SUFFIXES[2], ("", ""))
        # PulseAPI's name for the pattern wins over TCGdex's.
        self.assertEqual((ball["v"], ball["i"]), ("Team Rocket reverse", "https://p/r.webp?v=1"))

    def test_variant_on_order_is_that_print_only(self):
        r = result(variants={"M2a-004": VARIANTS}, owned_finishes={"4": set()})
        _, variants = missing_cards.binder_data([r], {"m2a-004 energy": ["Cardmarket"]})
        on_order = {(c["n"], c.get("v")): c.get("r") for c in variants["cards"]}
        self.assertEqual(on_order[("004", "Energy reverse")], ["Cardmarket"])
        self.assertIsNone(on_order[("004", None)])

    def test_holo(self):
        holo = missing_cards.is_holo
        self.assertTrue(holo(card("001", "x"), "C", False, "Energy reverse"))  # reverse holo
        self.assertTrue(holo(card("194", "x"), None, True))                      # past the printed count
        self.assertTrue(holo(card("010", "x"), "R", False))
        self.assertTrue(holo(card("010", "x"), "Double rare", False))
        self.assertFalse(holo(card("010", "x"), "U", False))
        self.assertFalse(holo(card("010", "x"), "Common", False))
        self.assertTrue(holo(card("003", "メガヤンマex"), None, False))         # no rarity: ex
        self.assertFalse(holo(card("004", "ケムッソ"), None, False))

    def test_holo_flags_use_the_exports_rarities(self):
        rarities = {("MEGA Dream ex", "Japanese"): {"1": "R", "3": "DR"}}
        cs = missing_cards.binder_data([result()], rarities=rarities)[0]["cards"]
        self.assertEqual([c.get("h") for c in cs], [1, 1, None, 1])

    def test_is_ex(self):
        self.assertTrue(missing_cards._is_ex({"name": "Pikachu ex"}))
        self.assertTrue(missing_cards._is_ex({"name": "メガリザードンXex"}))
        self.assertFalse(missing_cards._is_ex({"name": "Pokédex"}))


class WriteBinderHtmlTests(unittest.TestCase):
    def test_writes_page_with_data_and_nav(self):
        sets = missing_cards.binder_data([result(cards=[card("001", "</script>")])])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "pages", "binder.html")
            self.assertEqual(binder_page.write_binder_html(sets, path), 1)
            with open(path, encoding="utf-8") as f:
                page = f.read()
        blob = re.search(r'id="binder-data">(.*?)</script>', page, re.S).group(1)
        data = json.loads(blob)
        self.assertEqual(data["sets"][0]["cards"][0]["a"], "</script>")
        self.assertIn('href="binder.html" title="Binders" aria-current="page"', page)
        self.assertIn('<div class="series"><h2>Mega Evolution</h2><div class="row">'
                      '<button type="button" class="tile" data-key="M2a-Japanese"', page)
        self.assertIn(f'<img src="{missing_cards.SCRYDEX_IMAGES}/m2a_ja-logo/logo"', page)
        # The settings are in the gear's window, not on the page.
        window = re.search(r'<dialog id="settings".*?</dialog>', page, re.S).group(0)
        for control in ('name="pockets" value="12"', 'id="secret"', 'id="showprices"'):
            self.assertIn(control, window)
            self.assertEqual(page.count(control), 1)
        self.assertEqual(window.count("<rect "), 4 + 9 + 12)

    def test_prices_are_embedded_and_refreshed(self):
        import card_prices
        sets = missing_cards.binder_data([result()])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "binder.html")
            binder_page.write_binder_html(sets, path, {"cards": {"M2a-004": {"pulse": ["1.50", "u", ""]}}})
            self.assertTrue(card_prices.refresh_html(
                path, {"asof": "15 Dec", "cards": {"M2a-004": {"pulse": ["2.00", "u", ""]}}}))
            with open(path, encoding="utf-8") as f:
                page = f.read()
        block = re.search(r'<script id="card-prices" type="application/json">(.*?)</script>', page, re.S)
        self.assertEqual(json.loads(block.group(1))["cards"]["M2a-004"]["pulse"][0], "2.00")

    def test_binder_prices_have_pulse_and_cardmarket(self):
        import card_prices
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "binder_prices.csv")
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write("Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID,Marketplace,"
                        "Price (GBP),Listed Price,Listed Currency,Condition,Grade,Seller,Quantity,Match,"
                        "Listing Title,URL\n"
                        "MEGA Dream ex,M2a,Japanese,001,x,M2a-001,pulseapi,1.25,1.25,GBP,,,,,exact,"
                        "UK market price,https://pulse\n"
                        "MEGA Dream ex,M2a,Japanese,001,x,M2a-001,cardmarket,0.85,1.00,EUR,,,,,exact,"
                        "low EUR 1.00 · trend EUR 2.00,https://cm\n")
            prices = card_prices.read_card_prices(os.path.join(d, "none.csv"), os.path.join(d, "none.csv"),
                                                  names={}, binder_path=path)
        got = prices["cards"]["M2a-001"]
        self.assertEqual(got["pulse"][:2], ["1.25", "https://pulse"])
        # Cardmarket's trend, in the price's currency.
        self.assertEqual(got["cm"][:2], ["1.70", "https://cm"])
        self.assertIsNotNone(prices["asof"])

    def test_no_sets(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "binder.html")
            self.assertEqual(binder_page.write_binder_html([], path), 0)
            with open(path, encoding="utf-8") as f:
                self.assertIn("No sets yet.", f.read())


if __name__ == "__main__":
    unittest.main()
