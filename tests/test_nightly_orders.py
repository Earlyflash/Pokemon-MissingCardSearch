"""nightly_orders.sh's check for cards ordered in another language."""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

OLD = "M2a-224 | 2026-11-09 | Cardmarket | 1 | seller A | Mega Froslass ex - UR - Korean - NM\n"


class TestNightlyOrders(unittest.TestCase):
    def run_night(self, before, added):
        """Runs it with a stand-in claude that appends `added` to ordered.txt."""
        with tempfile.TemporaryDirectory() as tmp:
            repo, data = os.path.join(tmp, "repo"), os.path.join(tmp, "data")
            os.makedirs(repo)
            os.makedirs(data)
            for name in ("nightly_orders.sh", "order_emails_prompt.txt", "ordered.py"):
                shutil.copy(os.path.join(REPO, name), repo)
            claude = os.path.join(tmp, "claude")
            with open(claude, "w") as f:
                f.write(f"#!/bin/sh\ncat >> ordered.txt <<'END'\n{added}END\n")
            os.chmod(claude, 0o755)
            with open(os.path.join(data, "ordered.txt"), "w") as f:
                f.write(before)
            env = {k: v for k, v in os.environ.items() if k != "NIGHTLY_UPDATED"}
            env.update(POKEMON_DATA_DIR=data, NIGHTLY_NO_UPDATE="1", CLAUDE=claude)
            subprocess.run(["sh", os.path.join(repo, "nightly_orders.sh")], env=env, check=True)
            problems = os.path.join(data, "logs", "nightly_problems.txt")
            if not os.path.exists(problems):
                return []
            with open(problems) as f:
                return f.read().splitlines()

    def test_a_new_korean_card_is_a_problem(self):
        added = ("M2-116 | 2026-12-20 | Cardmarket | 2 | seller J | Mega Charizard X ex - UR - Korean - NM\n"
                 "M2-113 | 2026-12-20 | Cardmarket | 3 | seller V | Mega Sharpedo ex - SAR - Japanese - NM\n")
        problems = self.run_night(OLD, added)
        self.assertEqual(len(problems), 1)
        self.assertIn("another language", problems[0])
        self.assertIn("M2-116", problems[0])

    def test_cards_already_listed_and_japanese_ones_are_not(self):
        added = "M2-113 | 2026-12-20 | Cardmarket | 3 | seller V | Mega Sharpedo ex - SAR - Japanese - NM\n"
        self.assertEqual(self.run_night(OLD, added), [])

    def test_a_first_run_with_no_ordered_txt_still_checks(self):
        added = "M2-116 | 2026-12-20 | Cardmarket | 2 | seller J | Mega Charizard X ex - UR - Chinese - NM\n"
        self.assertEqual(len(self.run_night("", added)), 1)


if __name__ == "__main__":
    unittest.main()
