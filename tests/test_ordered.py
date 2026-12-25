"""ordered.py tests: reading and pruning ordered.txt."""
import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ordered  # noqa: E402


class ParseLineTests(unittest.TestCase):
    def test_card_id_with_notes(self):
        self.assertEqual(ordered.parse_line("me01-161 | 2026-09-28 | Cardmarket | 123"),
                         ("me01-161", 1, None))

    def test_card_id_with_finish(self):
        self.assertEqual(ordered.parse_line("M2a-032 Energy | 2026-10-01"), ("m2a-032 energy", 1, None))
        self.assertEqual(ordered.parse_line("M2a-032 normal"), ("m2a-032", 1, None))
        self.assertEqual(ordered.card_key("M2a-032", "ball"), "m2a-032 ball")
        self.assertEqual(ordered.card_key("M2a-032", None), "m2a-032")

    def test_wants_list_line_with_notes(self):
        self.assertEqual(ordered.parse_line("2 Switch (Black Bolt) | 2026-09-28 | Cardmarket"),
                         (None, 2, "switch (black bolt)"))

    def test_comments_and_blanks(self):
        self.assertIsNone(ordered.parse_line("# me01-161"))
        self.assertIsNone(ordered.parse_line("   "))
        self.assertEqual(ordered.parse_line("Blaine's Quiz #1 (Gym Heroes)")[2],
                         "blaine's quiz #1 (gym heroes)")

    def test_read_ordered_shops(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ordered.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("me01-161 | 2026-09-28 | Cardmarket | 1\nme01-161 | 2026-09-29 | Deckd | 2\n"
                        "M2a-032 energy | 2026-10-01 | Cardmarket\nme01-001\n# me01-002 | x | Gone\n"
                        "1 Switch (Black Bolt) | 2026-09-28 | Cardmarket\n")
            self.assertEqual(ordered.read_ordered_shops(path),
                             {"me01-161": ["Cardmarket", "Deckd"], "m2a-032 energy": ["Cardmarket"],
                              "me01-001": []})

    def test_read_ordered_ignores_notes(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ordered.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("M2a-003 | 2026-09-20 | Japan2UK | #1001\n1 Switch (Black Bolt) | x\n")
            ids, names = ordered.read_ordered(path)
        self.assertEqual(ids, {"m2a-003"})
        self.assertEqual(names, {"switch (black bolt)": 1})


class EitherTests(unittest.TestCase):
    """A reverse holo whose pattern the order doesn't say ("M2a-140 either")."""

    def write(self, d, text):
        path = os.path.join(d, "ordered.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_parsed_and_counted_for_both_patterns(self):
        self.assertEqual(ordered.parse_line("M2a-140 either | x"), ("m2a-140 either", 1, None))
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, "M2a-140 either | 2026-12-20 | Cardmarket | 1\n")
            self.assertEqual(ordered.read_ordered(path)[0], {"m2a-140 energy", "m2a-140 ball"})
            self.assertEqual(ordered.read_ordered_shops(path),
                             {"m2a-140 energy": ["Cardmarket"], "m2a-140 ball": ["Cardmarket"]})

    def prune(self, text, missing):
        checked = {"m2a-140", "m2a-140 energy", "m2a-140 ball"}
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, text)
            arrived, _ = ordered.prune_arrived(path, checked, missing,
                                               today=datetime.date(2026, 12, 22))
            with open(path, encoding="utf-8") as f:
                return arrived, f.read()

    def test_stays_until_a_pattern_turns_up(self):
        text = "M2a-140 either | a\n"
        self.assertEqual(self.prune(text, {"m2a-140 energy", "m2a-140 ball"}), ([], text))

    def test_one_line_arrives_per_pattern_in(self):
        text = "M2a-140 either | a\nM2a-140 either | b\nM2a-140 either | c\n"
        self.assertEqual(self.prune(text, {"m2a-140 energy"}),
                         (["M2a-140 either | a"], "M2a-140 either | b\nM2a-140 either | c\n"))
        self.assertEqual(self.prune(text, set()),
                         (["M2a-140 either | a", "M2a-140 either | b"], "M2a-140 either | c\n"))

    def test_a_pattern_ordered_by_name_takes_its_own_arrival(self):
        text = "M2a-140 ball | a\nM2a-140 either | b\n"
        self.assertEqual(self.prune(text, {"m2a-140 energy"}), (["M2a-140 ball | a"], "M2a-140 either | b\n"))
        self.assertEqual(self.prune(text, set()), (["M2a-140 ball | a", "M2a-140 either | b"], ""))

    def test_a_later_run_does_not_count_the_same_copy_again(self):
        checked = {"m2a-140 energy", "m2a-140 ball"}
        for first in ("either", "energy"):
            with self.subTest(first=first), tempfile.TemporaryDirectory() as d:
                path = self.write(d, f"M2a-140 {first} | a\nM2a-140 either | b\n")
                prune = lambda missing: ordered.prune_arrived(path, checked, missing)[0]  # noqa: E731
                self.assertEqual(prune({"m2a-140 ball"}), [f"M2a-140 {first} | a"])
                self.assertEqual(prune({"m2a-140 ball"}), [])
                self.assertEqual(prune(set()), ["M2a-140 either | b"])


class PruneArrivedTests(unittest.TestCase):
    def write(self, d, text):
        path = os.path.join(d, "ordered.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_moves_arrived_cards_and_keeps_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, "# note\nme01-001 | a\nme01-002 | b\nsv08-001\n\n1 Switch\n")
            arrived, names = ordered.prune_arrived(
                path, {"me01-001", "me01-002"}, {"me01-002"},
                today=datetime.date(2026, 10, 1))
            with open(path, encoding="utf-8") as f:
                left = f.read()
            with open(os.path.join(d, "ordered_arrived.txt"), encoding="utf-8") as f:
                moved = f.read()
        self.assertEqual(arrived, ["me01-001 | a"])
        self.assertEqual(names, 1)
        self.assertEqual(left, "# note\nme01-002 | b\nsv08-001\n\n1 Switch\n")
        self.assertEqual(moved, "me01-001 | a | arrived 2026-10-01\n")

    def test_appends_to_existing_arrived_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, "me01-001\n")
            arrived_path = os.path.join(d, "done.txt")
            with open(arrived_path, "w", encoding="utf-8") as f:
                f.write("old | arrived 2026-09-01\n")
            ordered.prune_arrived(path, {"me01-001"}, set(), arrived_path,
                                  today=datetime.date(2026, 10, 1))
            with open(arrived_path, encoding="utf-8") as f:
                self.assertEqual(f.read().splitlines(),
                                 ["old | arrived 2026-09-01", "me01-001 | arrived 2026-10-01"])

    def test_nothing_arrived_leaves_files_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, "me01-001\n")
            self.assertEqual(ordered.prune_arrived(path, set(), set()), ([], 0))
            self.assertEqual(os.listdir(d), ["ordered.txt"])

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ordered.prune_arrived(os.path.join(d, "none.txt"), {"a-1"}, set()),
                             ([], 0))
            self.assertEqual(os.listdir(d), [])


class SortFileTests(unittest.TestCase):
    def test_sorts_by_date_shop_order_number(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "ordered.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("# card id | date | shop | order | seller | card\n"
                        "M6a-109 | 2026-10-06 | Japan2UK | 182506 | Toxtricity\n"
                        "M3-096 | 2026-10-03 | Cardmarket | 2 | seller zed | Mega Clefable ex\n"
                        "M6-097 | 2026-10-03 | Cardmarket | 2 | seller zed | Adventuring Lantern\n"
                        "M2-001 | 2026-10-03 | Cardmarket | 10 | seller aaa | Oddish\n"
                        "\n"
                        "# cancelled M3-108 | 2026-10-03 | Cardmarket | 1 | seller Kard | Jacinthe\n"
                        "M5-082 | 2026-10-03 | Cardmarket | 3 | seller alpha | Fomantis\n"
                        "S10b-028 | 2026-09-30 | Radam's | 00326 | Pikachu\n"
                        "M1S-080 | 2026-10-03 | Cardmarket | 1 | seller Kard | Mega Kangaskhan ex\n")
            ordered.sort_file(path)
            with open(path, encoding="utf-8") as f:
                cards = [line.split(" | ")[0] for line in f.read().splitlines()]
        self.assertEqual(cards, ["# card id", "S10b-028", "# cancelled M3-108", "M1S-080",
                                 "M3-096", "M6-097", "M5-082", "M2-001", "M6a-109"])


if __name__ == "__main__":
    unittest.main()


class ArrivedOrdersTests(unittest.TestCase):
    def write(self, d, name, text):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_only_fully_arrived_unfiled_orders(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "ordered.txt",
                       "me01-002 | 2026-10-01 | Cardmarket | 222 | seller B | still coming\n"
                       "# cancelled me01-003 | 2026-10-01 | Cardmarket | 111 | seller A | refunded\n")
            self.write(d, ordered.ARRIVED_NAME,
                       "me01-001 | 2026-10-01 | Cardmarket | 111 | seller A | x | arrived 2026-10-09\n"
                       "me01-004 | 2026-10-01 | Cardmarket | 111 | seller A | y | arrived 2026-10-09\n"
                       "me01-005 | 2026-10-01 | Cardmarket | 222 | seller B | z | arrived 2026-10-09\n"
                       "me01-006 | 2026-10-02 | Deckd | D-9 | w | arrived 2026-10-10\n"
                       "me01-007 | 2026-10-03 | CardCargo | 5 | v | arrived 2026-10-10\n"
                       "me01-008 | arrived 2026-10-10\n")
            self.write(d, ordered.FILED_NAME, "cardcargo | 5 | 2 emails moved | filed 2026-10-10\n")
            orders = ordered.arrived_orders(os.path.join(d, "ordered.txt"))
            # 111 is done (its cancelled card doesn't hold it up), 222 still
            # has a card on order, CardCargo 5 is filed, the last line has no order.
            self.assertEqual(list(orders), [("Cardmarket", "111"), ("Deckd", "D-9")])
            self.assertEqual(len(orders[("Cardmarket", "111")]), 2)

    def test_missing_files(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ordered.arrived_orders(os.path.join(d, "ordered.txt")), {})
