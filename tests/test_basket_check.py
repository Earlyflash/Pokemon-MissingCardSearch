"""basket_check.py tests: a pasted Cardmarket basket against what's owned and on order."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import basket_check as bc  # noqa: E402

EXPORT = """Product Name,Set Name,Card Number,Language,Material/Finish,Quantity
N's Vanillish,MEGA Dream ex,038,Japanese,Normal,1
N's Vanillish,MEGA Dream ex,038,Japanese,Energy Reverse Holofoil,1
Mega Diancie ex,MEGA Dream ex,227,Japanese,,1
Bouffalant,MEGA Dream ex,140,Japanese,Normal,1
Archaludon,Terastal Festival ex,113,Japanese,,1
Mega Froslass ex,Ascended Heroes,265,English,,3
Pikachu V-UNION,25th Anniversary Collection,025,Japanese,,1
"""
CARDS = """Set Name,TCGdex Set,Language,Card Number
MEGA Dream ex,M2a,Japanese,038
Terastal Festival ex,SV8a,Japanese,113
Ascended Heroes,me02.5,English,265
25th Anniversary Collection,,Japanese,25
"""
ORDERED = """M7-093 | 2026-12-25 | Japan Game & TCG Market | 1041 | Mega Absol Z ex
M2a-068 ball | 2026-12-20 | Cardmarket | 1 | seller Tanuki-C | Mismagius
M2a-006 either | 2026-12-20 | Cardmarket | 1 | seller Tanuki-C | Beautifly
Riolu (Aura Seeker, number unknown) | 2026-12-05 | Cardmarket | 2 | seller LeMoe86 | Riolu
# cancelled M5-110 | 2026-12-06 | Cardmarket | 3 | seller t | Rust Syndicate Grunt
"""
SET_MAP = {"Japanese": {"Aura Seeker": "M7", "Abyss Eye": "M5", "25th Anniversary Collection": "S8a"}}


def paste(name, code, note="", price="0.69", quantity=1):
    return f"        {quantity}x    {name} ({code})    \n#{code.split()[1]}\nNM\n\n{note}\n    £{price}\n"


class BasketTests(unittest.TestCase):
    def check(self, text):
        with tempfile.TemporaryDirectory() as d:
            for name, content in (("rarecandy_export.csv", EXPORT), ("distribution_cards.csv", CARDS),
                                  ("ordered.txt", ORDERED), ("map.json", json.dumps(SET_MAP))):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(content)
            cards, unread = bc.parse_basket(text)
            self.assertEqual(unread, [])
            return [(verdict, why) for _, verdict, why in
                    bc.check(cards, bc.Collection(d, os.path.join(d, "map.json")))]

    def verdicts(self, text):
        return [v for v, _ in self.check(text)]

    def test_parses_a_pasted_order(self):
        text = "Pokémon Singles (2)\n            Name    Info.    Price\n" + paste(
            "N's Vanillish", "xm2a 038", "Pack Fresh and Sleeved (Energy)") + "1x Fan Rotom (xm2a 139)\n#139\nNM\n"
        cards, unread = bc.parse_basket(text)
        self.assertEqual([(c["name"], c["code"], c["number"], c["price"]) for c in cards],
                         [("N's Vanillish", "xm2a", "038", 0.69), ("Fan Rotom", "xm2a", "139", None)])
        self.assertEqual(unread, [])

    def test_a_card_line_with_no_number_is_reported(self):
        line = "1x Farigiraf ex (Cyber Judge) - UR - Japanese - NM 1.26 GBP"
        self.assertEqual(bc.parse_basket(line), ([], [line]))

    def test_patterns_from_sellers_notes(self):
        for note, want in (("Sleeved (Energy)", "energy"), ("water energy", "energy"), ("dragon", "energy"),
                           ("normal type", "energy"), ("Love ball", "ball"), ("Sleeved (R)", "ball"),
                           ("", None), ("NM", None), ("Energy or ball, your choice", None)):
            self.assertEqual(bc.pattern_of(note), want, note)

    def test_owned_and_ordered(self):
        self.assertEqual(self.verdicts(paste("Mega Diancie ex", "m2a 227") + paste("Mega Absol Z ex", "m7 093")
                                       + paste("Rust Syndicate Grunt", "m5 110")),
                         [bc.OWNED, bc.ON_ORDER, bc.NEEDED])

    def test_reverse_holo_with_a_known_pattern(self):
        self.assertEqual(self.verdicts(paste("N's Vanillish", "xm2a 038", "Energy")
                                       + paste("N's Vanillish", "xm2a 038", "Ball")
                                       + paste("Mismagius", "xm2a 068", "Ball")),
                         [bc.OWNED, bc.NEEDED, bc.ON_ORDER])

    def test_reverse_holo_with_no_pattern_given(self):
        got = self.check(paste("N's Vanillish", "xm2a 038") + paste("Bouffalant", "xm2a 140"))
        self.assertEqual([v for v, _ in got], [bc.CHECK, bc.NEEDED])
        self.assertIn("ball (V.2)", got[0][1])

    def test_an_either_order_might_be_the_same_one(self):
        got = self.check(paste("Beautifly", "xm2a 006", "Energy") + paste("Beautifly", "xm2a 006"))
        self.assertEqual([v for v, _ in got], [bc.CHECK, bc.CHECK])
        self.assertIn("Tanuki-C", got[0][1])

    def test_twice_in_the_basket(self):
        self.assertEqual(self.verdicts(paste("Bouffalant", "xm2a 140", "Energy") + paste("Bouffalant", "xm2a 140", "Love ball")
                                       + paste("Bouffalant", "xm2a 140", "Energy")),
                         [bc.NEEDED, bc.NEEDED, bc.TWICE])
        self.assertEqual(self.verdicts(paste("Pokégear 3.0", "m7 099", quantity=2)), [bc.NEEDED, bc.TWICE])

    def test_other_sets_reverse_holos_arent_told_apart(self):
        self.assertEqual(self.verdicts(paste("Archaludon", "xsv8a 113") + paste("Abra", "xsv8a 057")),
                         [bc.CHECK, bc.NEEDED])

    def test_an_order_with_no_card_number(self):
        got = self.check(paste("Riolu", "m7 085"))
        self.assertEqual(got[0][0], bc.CHECK)
        self.assertIn("LeMoe86", got[0][1])

    def test_sets_that_cant_be_matched_by_code(self):
        got = self.check(paste("Mega Froslass ex", "asc 265") + paste("Pikachu V-UNION", "s8a 025")
                         + paste("Judge", "paf 228"))
        self.assertEqual([v for v, _ in got], [bc.CHECK] * 3)
        self.assertIn("Ascended Heroes", got[0][1])
        self.assertIn("25th Anniversary", got[1][1])


if __name__ == "__main__":
    unittest.main()
