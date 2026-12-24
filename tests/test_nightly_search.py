"""nightly_search.sh's problem list, run with stand-ins for every step."""
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

GOOD = """
28/61 missing card(s) found for sale; buying the cheapest of each comes to GBP 1.00 before shipping.
  deckdhq: 9 offer(s)
  pulseapi: 61 price(s)
Wrote 341 spare price(s) to /data/spare_prices.csv
"""
BAD = """
[japan2uk] Nihil Zero: search failed: <urlopen error [Errno -3] Temporary failure in name resolution>
[japan2uk] done in 11s: 11 offer(s), 4 set(s) failed, 7 page(s) fetched (6/17 finished)
  deckdhq: 9 offer(s)
  japan2uk: 11 offer(s), 4 set(s) failed
  totalcards: 3 offer(s), 8 set(s) failed
  pulseapi: 50 price(s), 1 set(s) failed
Wrote 300 spare price(s) (2 set(s) failed) to /data/spare_prices.csv
"""


class TestNightlySearch(unittest.TestCase):
    def run_night(self, output, status=0, old_log="", history_status=0):
        with tempfile.TemporaryDirectory() as tmp:
            repo, data = os.path.join(tmp, "repo"), os.path.join(tmp, "data")
            os.makedirs(repo)
            os.makedirs(os.path.join(data, "logs"))
            shutil.copy(os.path.join(REPO, "nightly_search.sh"), repo)
            for name in ("arrived_emails.sh", "alert_email.sh"):
                path = os.path.join(repo, name)
                with open(path, "w") as f:
                    f.write("#!/bin/sh\n")
                os.chmod(path, 0o755)
            for name in ("wants_list.py", "value_history.py"):
                with open(os.path.join(repo, name), "w") as f:
                    f.write(f"import sys\nsys.exit({history_status if name.startswith('value') else 0})\n")
            with open(os.path.join(repo, "price_search.py"), "w") as f:
                f.write(f"import sys\nprint({output!r})\nsys.exit({status})\n")
            log = os.path.join(data, "logs", "nightly_search.log")
            with open(log, "w") as f:
                f.write(old_log)
            env = {k: v for k, v in os.environ.items()
                   if k not in ("CLOUDFLARE_API_TOKEN", "RARECANDY_PROFILE", "NIGHTLY_UPDATED")}
            env.update(POKEMON_DATA_DIR=data, NIGHTLY_NO_UPDATE="1")
            subprocess.run(["sh", os.path.join(repo, "nightly_search.sh")], env=env, check=True)
            with open(log) as f:
                self.assertIn(output, f.read())
            problems = os.path.join(data, "logs", "nightly_problems.txt")
            if not os.path.exists(problems):
                return []
            with open(problems) as f:
                return f.read().splitlines()

    def test_failed_set_searches_are_a_problem(self):
        problems = self.run_night(BAD)
        self.assertEqual(len(problems), 1)
        self.assertIn("japan2uk (4), totalcards (8), pulseapi (1), spare prices (2).", problems[0])
        self.assertIn("First error: [japan2uk] Nihil Zero: search failed: <urlopen error", problems[0])

    def test_a_good_night_has_no_problems_whatever_the_night_before(self):
        self.assertEqual(self.run_night(GOOD, old_log=BAD), [])

    def test_a_crash_is_a_problem(self):
        problems = self.run_night(GOOD, status=3)
        self.assertEqual(len(problems), 1)
        self.assertIn("price_search.py failed (exit 3)", problems[0])

    def test_prices_not_saved_is_a_problem(self):
        problems = self.run_night(GOOD, history_status=1)
        self.assertEqual(len(problems), 1)
        self.assertIn("value_history.py failed (exit 1)", problems[0])


if __name__ == "__main__":
    unittest.main()
