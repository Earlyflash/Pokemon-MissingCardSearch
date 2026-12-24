import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import missing_cards  # noqa: E402
import rarity  # noqa: E402

HEADER = ("Product Name,Set Name,Purchase Date,Card Number,Language,Material/Finish,"
          "Grading Company,Grade,Purchase Price,Quantity,Promo Info,Rarity,Notes\n")

JA_LISTING = [{"id": "M2a", "name": "MEGAドリームex"}, {"id": "M5", "name": "アビスアイ"}]
EN_LISTING = [
    {"id": "me01", "name": "Mega Evolution"},
    {"id": "mep", "name": "Mega Evolution Black Star Promos"},
    {"id": "sv08", "name": "Surging Sparks"},
]

M2A_JA = {"id": "M2a", "name": "MEGAドリームex", "releaseDate": "2025-11-28",
          "serie": {"id": "M", "name": "ポケモンカードゲーム MEGA"}, "cards": [
    {"id": "M2a-001", "localId": "001", "name": "フシギダネ"},
    {"id": "M2a-002", "localId": "002", "name": "フシギソウ"},
    {"id": "M2a-003", "localId": "003", "name": "メガフシギバナex"},
]}
ME01_EN = {"id": "me01", "name": "Mega Evolution", "releaseDate": "2025-09-26",
           "serie": {"id": "me", "name": "Mega Evolution"}, "cards": [
    {"id": "me01-001", "localId": "001", "name": "Bulbasaur"},
    {"id": "me01-002", "localId": "002", "name": "Ivysaur"},
    {"id": "me01-TG01", "localId": "TG01", "name": "Pikachu"},
]}


CARDMARKET_PRODUCTS = {"products": [
    {"idProduct": 2, "name": "Ivysaur [Leech Seed]", "idExpansion": 9},
    {"idProduct": 3, "name": "Mega Venusaur ex", "idExpansion": 9},
]}


def fake_fetch(url, verbose=False):
    routes = {
        "/ja/sets": JA_LISTING,
        "/en/sets": EN_LISTING,
        "/ja/sets/M2a": M2A_JA,
        "/en/sets/me01": ME01_EN,
        # M2a-001 deliberately has no Cardmarket product.
        "/ja/cards/M2a-001": {"id": "M2a-001", "pricing": {}},
        "/ja/cards/M2a-002": {"id": "M2a-002", "pricing": {"cardmarket": {"idProduct": 2}},
                              "rarity": "None"},
        "/ja/cards/M2a-003": {"id": "M2a-003", "pricing": {"cardmarket": {"idProduct": 3}},
                              "rarity": "Special illustration rare"},
        "products_singles_6.json": CARDMARKET_PRODUCTS,
    }
    for suffix, payload in routes.items():
        if url.endswith(suffix):
            return payload
    return None if "/sets/" in url else []


def write_export(rows):
    """rows of (name, set name, number, language, quantity[, finish])."""
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
    f.write(HEADER)
    for name, set_name, number, lang, qty, *finish in rows:
        f.write(f"{name},{set_name},,{number},{lang},{''.join(finish)},,,1.00,{qty},,C,\n")
    f.close()
    return f.name


def prints(card_id, ball="pokeball"):
    """A TCGdex card record with a normal print and two reverse holos."""
    return {"id": card_id, "variants_detailed": [
        {"type": "normal", "thirdParty": {"cardmarket": 10}},
        {"type": "reverse", "foil": "energy", "thirdParty": {"cardmarket": 11}},
        {"type": "reverse", "foil": ball, "thirdParty": {"cardmarket": 12}},
    ]}


def fake_fetch_prints(url, verbose=False):
    """fake_fetch, with M2a-001 and -002 in three prints and -003 (an ex) in one."""
    for card_id, ball in (("M2a-001", "loveball"), ("M2a-002", "team-rocket")):
        if url.endswith(f"/ja/cards/{card_id}"):
            return prints(card_id, ball)
    return fake_fetch(url, verbose)


_PRINTS_DIR = tempfile.TemporaryDirectory()


def setUpModule():
    # main() writes missing_prints.csv next to --out; keep it out of the temp
    # folder the tests' --out files share (an absolute name wins in join).
    patcher = patch.object(missing_cards, "PRINTS_NAME",
                           os.path.join(_PRINTS_DIR.name, "missing_prints.csv"))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    patcher = patch.object(missing_cards, "HTML_NAME",
                           os.path.join(_PRINTS_DIR.name, "missing_cards.html"))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    # Nor the binder page and the card list for its prices.
    for name, file in (("BINDER_HTML_NAME", "binder.html"), ("BINDER_CARDS_NAME", "binder_cards.csv"),
                       ("DISTRIBUTION_NAME", "distribution.csv"),
                       ("DISTRIBUTION_CARDS_NAME", "distribution_cards.csv"),
                       ("SET_RARITIES_NAME", "set_rarities.json"),
                       ("DISTRIBUTION_HTML_NAME", "distribution.html")):
        patcher = patch.object(missing_cards, name, os.path.join(_PRINTS_DIR.name, file))
        patcher.start()
        unittest.addModuleCleanup(patcher.stop)
    # Nor the real English names cache in ~/PokemonData.
    patcher = patch.object(missing_cards, "DEFAULT_NAMES_CACHE",
                           os.path.join(_PRINTS_DIR.name, "english_names.json"))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    patcher = patch.object(missing_cards, "DEFAULT_RARITIES_CACHE",
                           os.path.join(_PRINTS_DIR.name, "rarities.json"))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    # No test reaches scrydex unless it patches _fetch_text itself.
    patcher = patch.object(missing_cards, "_fetch_text", return_value=None)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    # Cardmarket's product list comes from the tests' patched _fetch_json too.
    patcher = patch.object(
        missing_cards, "cardmarket_products",
        lambda: missing_cards.binder_cover._fetch_json(missing_cards.PRODUCTS_URL))
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    unittest.addModuleCleanup(_PRINTS_DIR.cleanup)


# The real one, before setUpModule() patches it.
cardmarket_products = missing_cards.cardmarket_products


class CardmarketProductsTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.cache = cache.name
        patcher = patch.object(missing_cards, "DEFAULT_PRICE_CACHE", self.cache)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_old_copy_is_rechecked_and_shared_with_the_wants_list(self):
        body = json.dumps(CARDMARKET_PRODUCTS)
        with patch.object(missing_cards.SearchContext, "_get",
                          side_effect=[(200, body, {"ETag": '"v1"'}), (304, None, {})]) as get:
            self.assertEqual(cardmarket_products(), CARDMARKET_PRODUCTS)
            # As wants_list.py reads it: from the cache, with no request.
            ctx = missing_cards.SearchContext(missing_cards.CARDMARKET, cache_dir=self.cache)
            self.assertEqual(ctx.fetch(missing_cards.PRODUCTS_URL, as_json=True, timeout=120),
                             CARDMARKET_PRODUCTS)
            self.assertEqual(get.call_count, 1)
            # The next night it's only asked whether it has changed.
            path = ctx._cache_path(missing_cards.PRODUCTS_URL, {})
            os.utime(path, (0, 0))
            self.assertEqual(cardmarket_products(), CARDMARKET_PRODUCTS)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args.args[1], {"If-None-Match": '"v1"'})

    def test_a_failed_download_gives_none(self):
        with patch.object(missing_cards.SearchContext, "_get", side_effect=OSError("down")), \
                redirect_stdout(io.StringIO()) as out:
            self.assertIsNone(cardmarket_products())
        self.assertIn("down", out.getvalue())


class NormalizeNumberTests(unittest.TestCase):
    def test_leading_zeros_hash_and_total_are_ignored(self):
        for raw in ("076", "#76", "76/193", " 0076 "):
            self.assertEqual(missing_cards.normalize_number(raw), "76")

    def test_lettered_numbers(self):
        self.assertEqual(missing_cards.normalize_number("TG01"), "TG1")
        self.assertEqual(missing_cards.normalize_number("tg1"), "TG1")
        self.assertEqual(missing_cards.normalize_number("SV001"), "SV1")

    def test_zero_and_blank(self):
        self.assertEqual(missing_cards.normalize_number("000"), "0")
        self.assertEqual(missing_cards.normalize_number(""), "")
        self.assertEqual(missing_cards.normalize_number(None), "")


class ReadOwnedTests(unittest.TestCase):
    def test_groups_by_set_and_language(self):
        path = write_export([
            ("Bulbasaur", "MEGA Dream ex", "1", "Japanese", 1),
            ("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 2),
            ("Bulbasaur", "Mega Evolution", "1", "English", 1),
            ("Energy", "", "", "English", 1),
        ])
        with redirect_stdout(io.StringIO()):
            owned = missing_cards.read_owned(path)
        os.unlink(path)
        self.assertEqual(owned, {
            ("MEGA Dream ex", "Japanese"): {"1"},
            ("Mega Evolution", "English"): {"1"},
        })

    def test_rarities(self):
        path = write_export([("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1)])
        rarities = {}
        with redirect_stdout(io.StringIO()):
            missing_cards.read_owned(path, rarities=rarities)
        os.unlink(path)
        self.assertEqual(rarities, {("MEGA Dream ex", "Japanese"): {"1": "C"}})

    def test_basic_energy_with_no_number_is_numbered_by_type(self):
        path = write_export([
            ("Basic Fire Energy", "30th Celebration", "", "Japanese", 1),
            ("Basic Darkness Energy", "30th Celebration", "", "Japanese", 1),
            ("Call Energy", "Moonlit Pursuit", "", "Japanese", 1),
        ])
        with redirect_stdout(io.StringIO()):
            owned = missing_cards.read_owned(path)
        os.unlink(path)
        self.assertEqual(owned, {("30th Celebration", "Japanese"): {"FIR", "DAR"}})


class SparesTests(unittest.TestCase):
    def export(self, *rows):
        """rows of (number, quantity, finish, grading company, purchase price)."""
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
        f.write(HEADER)
        for number, qty, finish, graded, paid in rows:
            f.write(f"X,MEGA Dream ex,,{number},Japanese,{finish},{graded},,{paid},{qty},,C,\n")
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def spares(self, *rows, official=None):
        copies = {}

        def fetch(url, verbose=False):
            got = fake_fetch(url, verbose)
            if official and url.endswith("/ja/sets/M2a"):
                got = {**got, "cardCount": {"official": official, "total": 3}}
            return got

        with redirect_stdout(io.StringIO()):
            owned = missing_cards.read_owned(self.export(*rows), copies=copies)
            with patch("binder_cover._fetch_json", side_effect=fetch):
                missing_cards._LISTING_CACHE.clear()
                results, _ = missing_cards.find_missing(
                    owned, {"japanese": {"mega dream ex": "M2a"}}, copies=copies)
        return copies, results[0]["spares"]

    def test_copies_beyond_the_first_are_spare(self):
        copies, spares = self.spares(("001", 3, "", "", "2.50"), ("002", 1, "", "", ""),
                                     ("003", 1, "", "", "9.00"), ("003", 2, "", "", ""))
        self.assertEqual(copies[("MEGA Dream ex", "Japanese")][("1", None)],
                         {"raw": 3, "graded": 0, "paid": "2.50", "finish": None})
        # 003's two rows add up, and keep the first purchase price given.
        self.assertEqual([(c["id"], c["spares"], c["paid"]) for c in spares],
                         [("M2a-001", 2, "2.50"), ("M2a-003", 2, "9.00")])

    def test_graded_copies_are_kept_not_spare(self):
        _, spares = self.spares(("001", 1, "", "PSA", ""), ("001", 2, "", "", ""),
                                ("002", 2, "", "PSA", ""), ("003", 1, "", "", ""))
        # 001: a slab and two raw copies, so both raw ones are spare; 002's
        # two slabs and 003's one copy aren't.
        self.assertEqual([(c["id"], c["spares"]) for c in spares], [("M2a-001", 2)])

    def test_each_finish_is_its_own_card(self):
        _, spares = self.spares(("001", 1, "", "", ""), ("001", 2, "Energy Reverse Holofoil", "", ""),
                                ("002", 1, "", "", ""), ("002", 1, "Love Ball Reverse Holofoil", "", ""))
        self.assertEqual([(c["id"], c["spares"], c["finish"], c["finish_name"]) for c in spares],
                         [("M2a-001", 1, "energy", "Energy Reverse Holofoil")])

    def test_base_cards_are_marked_secret_rares_arent(self):
        rows = (("001", 2, "", "", ""), ("002", 2, "", "", ""), ("003", 2, "", "", ""))
        _, spares = self.spares(*rows, official=2)
        self.assertEqual([(c["id"], c["base"]) for c in spares],
                         [("M2a-001", True), ("M2a-002", True), ("M2a-003", False)])
        # A set TCGdex gives no printed count for has no base cards.
        _, spares = self.spares(*rows)
        self.assertFalse(any(c["base"] for c in spares))

    def test_numbers_the_set_doesnt_list_have_no_spares(self):
        _, spares = self.spares(("099", 4, "", "", ""))
        self.assertEqual(spares, [])


class ResolveSetIdTests(unittest.TestCase):
    def setUp(self):
        missing_cards._LISTING_CACHE.clear()

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_exact_name_beats_ambiguous_substring(self, _):
        # "Mega Evolution" is a substring of the promo set's name too, which
        # binder_cover._find_set_id alone would treat as ambiguous.
        self.assertEqual(missing_cards.resolve_set_id("mega evolution", "English", {}), "me01")

    def test_own_languages_set_wins_for_a_shared_name(self):
        listings = {"/ja/sets": [{"id": "S10b", "name": "Pokémon GO"},
                                 {"id": "M6a", "name": "30th CELEBRATION"}],
                    "/en/sets": [{"id": "pgo", "name": "Pokémon GO"},
                                 {"id": "30th", "name": "30th Celebration"}]}

        def fetch(url, verbose=False):
            return next((v for k, v in listings.items() if url.endswith(k)), [])
        with patch("binder_cover._fetch_json", side_effect=fetch):
            resolve = missing_cards.resolve_set_id
            self.assertEqual(resolve("Pokémon GO", "English", {}), "pgo")
            self.assertEqual(resolve("Pokémon GO", "Japanese", {}), "S10b")
            self.assertEqual(resolve("30th Celebration", "English", {}), "30th")
            self.assertEqual(resolve("30th Celebration", "Japanese", {}), "M6a")

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_set_map_used_for_japanese_names(self, _):
        set_map = {"japanese": {"mega dream ex": "m2a"}}
        self.assertEqual(missing_cards.resolve_set_id("MEGA Dream ex", "Japanese", set_map), "M2a")

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_set_map_is_language_specific(self, _):
        set_map = {"japanese": {"mega dream ex": "m2a"}}
        with redirect_stdout(io.StringIO()):
            self.assertIsNone(missing_cards.resolve_set_id("MEGA Dream ex", "English", set_map))

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_cli_map_wins_over_file(self, _):
        set_map = {"japanese": {"mega dream ex": "M5"}, "cli": {"mega dream ex": "M2a"}}
        self.assertEqual(missing_cards.resolve_set_id("MEGA Dream ex", "Japanese", set_map), "M2a")

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_falls_back_to_binder_substring_search(self, _):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(missing_cards.resolve_set_id("Surging", "English", {}), "sv08")

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_listings_fetched_once(self, mock_fetch):
        missing_cards.resolve_set_id("Mega Evolution", "English", {})
        missing_cards.resolve_set_id("Mega Evolution", "English", {})
        listing_calls = [c for c in mock_fetch.call_args_list if c.args[0].endswith("/sets")]
        self.assertEqual(len(listing_calls), len({c.args[0] for c in listing_calls}))


class FinishTests(unittest.TestCase):
    def test_read_owned_collects_finishes_only_where_given(self):
        path = write_export([
            ("Bulbasaur", "MEGA Dream ex", "1", "Japanese", 1, "Normal"),
            ("Bulbasaur", "MEGA Dream ex", "1", "Japanese", 1, "Energy Reverse Holofoil"),
            ("Ivysaur", "MEGA Dream ex", "2", "Japanese", 1, "Poke Ball Reverse Holofoil"),
            ("Venusaur", "MEGA Dream ex", "3", "Japanese", 1),
            ("Bulbasaur", "Mega Evolution", "1", "English", 1),
        ])
        finishes = {}
        with redirect_stdout(io.StringIO()):
            missing_cards.read_owned(path, finishes)
        os.unlink(path)
        self.assertEqual(finishes, {("MEGA Dream ex", "Japanese"): {
            "1": {"normal", "energy"}, "2": {"ball"}, "3": {None}}})

    @patch("binder_cover._fetch_json", side_effect=fake_fetch_prints)
    def test_every_print_of_cards_with_reverse_holos(self, _):
        owned = {("MEGA Dream ex", "Japanese"): {"2", "3"}}
        finishes = {("MEGA Dream ex", "Japanese"): {"2": {"ball"}, "3": {None}}}
        with redirect_stdout(io.StringIO()):
            results, _ = missing_cards.find_missing(
                owned, {"japanese": {"mega dream ex": "M2a"}}, finishes)
        r = results[0]
        # The store search's list is unchanged: only M2a-001 has no copy at all.
        self.assertEqual([(c["id"], c.get("finish")) for c in r["missing"]], [("M2a-001", None)])
        self.assertEqual([(c["id"], c.get("finish"), c.get("finish_name")) for c in r["prints"]], [
            ("M2a-001", "normal", "Normal"),
            ("M2a-001", "energy", "Energy Reverse Holo"),
            ("M2a-001", "ball", "Love Ball Reverse Holo"),
            ("M2a-002", "normal", "Normal"),
            ("M2a-002", "energy", "Energy Reverse Holo"),
        ])
        self.assertEqual((r["owned_count"], r["total"]), (2, 3))
        self.assertIn("m2a-002 ball", r["card_keys"])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch_prints)
    def test_copy_with_no_finish_counts_as_normal(self, _):
        owned = {("MEGA Dream ex", "Japanese"): {"1", "2", "3"}}
        finishes = {("MEGA Dream ex", "Japanese"): {"1": {None}, "2": {"energy"}, "3": {None}}}
        with redirect_stdout(io.StringIO()) as log:
            results, _ = missing_cards.find_missing(
                owned, {"japanese": {"mega dream ex": "M2a"}}, finishes)
        self.assertEqual(results[0]["missing"], [])
        self.assertEqual([(c["id"], c["finish"]) for c in results[0]["prints"]], [
            ("M2a-001", "energy"), ("M2a-001", "ball"),
            ("M2a-002", "normal"), ("M2a-002", "ball")])
        self.assertIn("1 card(s) owned with no finish in the export, counted as normal: 1",
                      log.getvalue())

    @patch("binder_cover._fetch_json", side_effect=fake_fetch_prints)
    def test_arrived_reverse_holo_moves_out_of_ordered_txt(self, _):
        export = write_export([
            ("Bulbasaur", "MEGA Dream ex", "1", "Japanese", 1, "Energy Reverse Holofoil"),
            ("Venusaur", "MEGA Dream ex", "3", "Japanese", 1),
        ])
        with tempfile.TemporaryDirectory() as d:
            ordered = os.path.join(d, "ordered.txt")
            with open(ordered, "w", encoding="utf-8") as f:
                f.write("M2a-001 energy | a\nM2a-001 | b\nM2a-001 ball | c\n")
            out = os.path.join(d, "missing.csv")
            prints_out = os.path.join(d, "prints.csv")
            try:
                with redirect_stdout(io.StringIO()):
                    missing_cards.main(["--csv", export, "--out", out, "--min-complete", "0",
                                        "--prints-out", prints_out,
                                        "--ordered", ordered, "--no-english-names"])
            finally:
                os.unlink(export)
            with open(ordered, encoding="utf-8") as f:
                left = f.read()
            with open(out, newline="", encoding="utf-8-sig") as f:
                cards = list(csv.DictReader(f))
            with open(prints_out, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(left, "M2a-001 | b\nM2a-001 ball | c\n")
        # missing_cards.csv, for the store search, is by card as before.
        self.assertEqual(list(cards[0]), missing_cards.OUT_COLUMNS)
        self.assertEqual([r["Card Number"] for r in cards], ["002"])
        self.assertEqual([(r["Card Number"], r["Finish"]) for r in rows], [
            ("001", "Normal"), ("001", "Love Ball Reverse Holo"),
            ("002", "Normal"), ("002", "Energy Reverse Holo"), ("002", "Team Rocket Reverse Holo")])


class FindMissingTests(unittest.TestCase):
    def setUp(self):
        missing_cards._LISTING_CACHE.clear()

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_missing_cards_per_set(self, _):
        owned = {
            ("MEGA Dream ex", "Japanese"): {"1", "3"},
            ("Mega Evolution", "English"): {"2", "99"},
            ("Nonexistent Set", "English"): {"1"},
        }
        set_map = {"japanese": {"mega dream ex": "M2a"}}
        with redirect_stdout(io.StringIO()):
            results, unmatched = missing_cards.find_missing(owned, set_map)

        by_set = {r["set_name"]: r for r in results}
        self.assertEqual([c["id"] for c in by_set["MEGA Dream ex"]["missing"]], ["M2a-002"])
        self.assertEqual(by_set["MEGA Dream ex"]["owned_count"], 2)
        self.assertEqual(by_set["MEGA Dream ex"]["total"], 3)
        self.assertEqual([c["id"] for c in by_set["Mega Evolution"]["missing"]],
                         ["me01-001", "me01-TG01"])
        self.assertEqual(by_set["Mega Evolution"]["unknown_owned"], ["99"])
        self.assertEqual(unmatched, [("Nonexistent Set", "English", "no TCGdex set found")])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_never_uses_another_languages_card_list(self, _):
        # Japanese prints of a set TCGdex only has an English list for must not
        # be diffed against the English list: numbering differs between them.
        owned = {("Mega Evolution", "Japanese"): {"1"}}
        with redirect_stdout(io.StringIO()):
            results, unmatched = missing_cards.find_missing(owned, {})
        self.assertEqual(results, [])
        self.assertEqual(unmatched, [(
            "Mega Evolution", "Japanese",
            "matched TCGdex set 'me01', but neither TCGdex nor scrydex has a Japanese "
            "card list for it")])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_other_western_languages_use_english_list(self, _):
        owned = {("Mega Evolution", "German"): {"1"}}
        with redirect_stdout(io.StringIO()):
            results, _ = missing_cards.find_missing(owned, {})
        self.assertEqual(results[0]["tcgdex_lang"], "en")


SCRYDEX_PAGE = """
<div data-controller="x" data-x-value="{&quot;series&quot;:&quot;Mega Evolution&quot;,&quot;code&quot;:&quot;M7&quot;,&quot;total&quot;:3,&quot;printed_total&quot;:2,&quot;language&quot;:&quot;Japanese&quot;,&quot;release_date&quot;:&quot;2026/11/27&quot;}"></div>
<a href="/pokemon/cards/bellsprout/m7_ja-1"><div class="card" data-id="m7_ja-1"><img src="https://images.scrydex.com/pokemon/m7_ja-1/medium" /><div><span class="text-body-12 text-white text-center">Bellsprout #1</span></div></div></a>
<a href="/pokemon/cards/x/m7_ja-2"><div class="card" data-id="m7_ja-2"><div><span class="text-body-12 text-white text-center">Korrina&#39;s Seriousness #2</span></div></div></a>
<a href="/pokemon/cards/x/m7_ja-3"><div class="card" data-id="m7_ja-3"><div><span class="text-body-12 text-white text-center">Mega Lucario Z ex #3</span></div></div></a>
<a href="/pokemon/cards/x/m7_ja-3"><div class="card" data-id="m7_ja-3"><div><span class="text-body-12 text-white text-center">Mega Lucario Z ex #3</span></div></div></a>
"""


class ScrydexFallbackTests(unittest.TestCase):
    """A Japanese set TCGdex doesn't have yet is read from scrydex."""

    def test_parses_cards_in_tcgdex_shape(self):
        cards, detail = missing_cards.parse_scrydex_set(SCRYDEX_PAGE, "M7")
        self.assertEqual([(c["id"], c["localId"], c["name"]) for c in cards], [
            ("M7-001", "001", "Bellsprout"), ("M7-002", "002", "Korrina's Seriousness"),
            ("M7-003", "003", "Mega Lucario Z ex")])
        self.assertEqual(detail, {"cardCount": {"total": 3, "official": 2},
                                  "releaseDate": "2026-11-27",
                                  "serie": {"name": "Mega Evolution"}})

    def test_no_cards_is_none(self):
        self.assertEqual(missing_cards.parse_scrydex_set("<html></html>", "M7"), (None, None))
        self.assertEqual(missing_cards.parse_scrydex_set(None, "M7"), (None, None))

    @patch("binder_cover._fetch_json", return_value=None)
    def test_find_missing_falls_back_for_japanese_only(self, _):
        owned = {("Aura Seeker", "Japanese"): {"1"}, ("Aura Seeker", "English"): {"1"}}
        with patch.object(missing_cards, "_fetch_text", return_value=SCRYDEX_PAGE) as fetch, \
                redirect_stdout(io.StringIO()):
            results, unmatched = missing_cards.find_missing(owned, {"any": {"aura seeker": "M7"}})
        fetch.assert_called_once_with(f"{missing_cards.SCRYDEX_SETS}/m7_ja")
        r, = results
        self.assertEqual((r["language"], r["source"], r["tcgdex_lang"], r["total"]),
                         ("Japanese", "scrydex", "ja", 3))
        self.assertEqual([c["id"] for c in r["missing"]], ["M7-002", "M7-003"])
        self.assertEqual((r["series"], r["released"]), ("Mega Evolution", "2026-11-27"))
        self.assertEqual([u[:2] for u in unmatched], [("Aura Seeker", "English")])

    @patch("binder_cover._fetch_json")
    def test_scrydex_cards_skip_tcgdex_name_and_rarity_lookups(self, fetch):
        cards, _ = missing_cards.parse_scrydex_set(SCRYDEX_PAGE, "M7")
        r = {"tcgdex_lang": "ja", "source": "scrydex", "missing": cards}
        with redirect_stdout(io.StringIO()):
            missing_cards.add_english_names([r])
            missing_cards.add_rarities([r])
        fetch.assert_not_called()
        self.assertEqual(cards[1]["name_en"], "Korrina's Seriousness")
        self.assertIsNone(cards[1]["rarity"])


class RunExporterTests(unittest.TestCase):
    """The export with MEGA Dream ex finishes is retried, except when the
    login has expired, and falls back to one without them."""

    def run_with(self, results, login_saved=True, headful=False):
        """Run run_exporter with export.js answering `results` in turn: each
        (exit code, stderr). Returns (commands run, printed output)."""
        calls, answers = [], list(results)

        def fake_run(cmd, stderr=None, text=None):
            calls.append(cmd)
            code, err = answers.pop(0) if answers else (0, "")
            return subprocess.CompletedProcess(cmd, code, stderr=err if stderr else None)

        with tempfile.TemporaryDirectory() as tmp:
            cookies = os.path.join(tmp, "session.json")
            if login_saved:
                open(cookies, "w").close()
            out = io.StringIO()
            with patch.object(missing_cards.subprocess, "run", fake_run), \
                 patch.object(missing_cards.os.path, "isfile", lambda p: login_saved or p != cookies), \
                 patch.object(missing_cards.os.path, "isdir", lambda p: True), \
                 patch.object(missing_cards.shutil, "which", lambda n: "/usr/bin/node"), \
                 patch.object(missing_cards.sys, "stderr", io.StringIO()), \
                 redirect_stdout(out):
                missing_cards.run_exporter("me", os.path.join(tmp, "out.csv"), ["--cookies", cookies],
                                           headful=headful)
        return calls, out.getvalue()

    def test_finishes_are_asked_for_without_a_saved_login(self):
        # RareCandy's API gives them to anyone.
        calls, out = self.run_with([(0, "")], login_saved=False)
        self.assertEqual(len(calls), 1)
        self.assertIn("--m2a-variants", calls[0])
        self.assertNotIn("--scrape", calls[0])
        self.assertNotIn("login", out)

    def test_headful_scrapes_so_you_can_sign_in(self):
        calls, _ = self.run_with([(0, "")], headful=True)
        self.assertIn("--scrape", calls[0])
        self.assertIn("--headful", calls[0])

    def test_a_navigation_race_is_tried_again(self):
        calls, out = self.run_with([(1, "Export failed: Execution context was destroyed, most likely because of a navigation.\n"),
                                    (0, "")])
        self.assertEqual(["--m2a-variants" in c for c in calls], [True, True])
        self.assertNotIn("--headful", out)

    def test_repeated_failures_fall_back_without_finishes(self):
        error = (1, "Export failed: Execution context was destroyed\n")
        calls, out = self.run_with([error] * missing_cards.VARIANT_EXPORT_TRIES)
        self.assertEqual(["--m2a-variants" in c for c in calls],
                         [True] * missing_cards.VARIANT_EXPORT_TRIES + [False])
        self.assertIn("finishes failed 3 times (Export failed: Execution context was destroyed)", out)
        self.assertNotIn("--headful", out)

    def test_an_expired_login_is_not_retried(self):
        calls, out = self.run_with([(1, "Export failed: MEGA Dream ex (M2a) variant capture requires being "
                                        "signed in to rarecandy.com as the profile owner.\n")])
        self.assertEqual(["--m2a-variants" in c for c in calls], [True, False])
        self.assertIn("login has expired", out)
        self.assertIn("--headful", out)


class MainTests(unittest.TestCase):
    def setUp(self):
        missing_cards._LISTING_CACHE.clear()
        # Never touch a real ordered.txt next to the script.
        patcher = patch("missing_cards.DEFAULT_ORDERED",
                        os.path.join(tempfile.gettempdir(), "no-such-ordered.txt"))
        patcher.start()
        self.addCleanup(patcher.stop)

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_end_to_end_csv(self, _):
        export = write_export([
            ("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1),
            ("Ivysaur", "Mega Evolution", "002", "English", 1),
        ])
        out = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        try:
            with redirect_stdout(io.StringIO()):
                missing_cards.main(["--csv", export, "--out", out, "--min-complete", "0"])
            with open(out, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        finally:
            os.unlink(export)
            os.unlink(out)
        self.assertEqual(
            [(r["Set Name"], r["TCGdex Set"], r["Card Number"]) for r in rows],
            [("MEGA Dream ex", "M2a", "002"), ("MEGA Dream ex", "M2a", "003"),
             ("Mega Evolution", "me01", "001"), ("Mega Evolution", "me01", "TG01")],
        )

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_set_filter_and_map_flag(self, _):
        export = write_export([
            ("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1),
            ("Ivysaur", "Mega Evolution", "002", "English", 1),
        ])
        out = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        try:
            with redirect_stdout(io.StringIO()):
                missing_cards.main(["--csv", export, "--out", out, "--set", "mega dream ex",
                                    "--min-complete", "0",
                                    "--set-map", "", "--map", "MEGA Dream ex=M2a"])
            with open(out, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        finally:
            os.unlink(export)
            os.unlink(out)
        self.assertEqual({r["Set Name"] for r in rows}, {"MEGA Dream ex"})
        self.assertEqual(len(rows), 2)

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_json_output(self, _):
        import json
        export = write_export([("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1),
                               ("X", "Mystery", "5", "English", 1)])
        out = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        out_json = tempfile.NamedTemporaryFile(suffix=".json", delete=False).name
        try:
            with redirect_stdout(io.StringIO()):
                missing_cards.main(["--csv", export, "--out", out, "--json", out_json,
                                    "--min-complete", "0"])
            with open(out_json, encoding="utf-8") as f:
                data = json.load(f)
        finally:
            for p in (export, out, out_json):
                os.unlink(p)
        [m2a] = data["sets"]
        self.assertEqual((m2a["set_id"], m2a["tcgdex_lang"], m2a["owned"], m2a["total"]),
                         ("M2a", "ja", 1, 3))
        self.assertEqual(m2a["missing"][0], {
            "card_id": "M2a-002", "set_id": "M2a", "set_name": "MEGA Dream ex",
            "local_id": "002", "name": "フシギソウ", "name_en": "Ivysaur",
            "language": "Japanese",
            "tcgdex_lang": "ja", "rarity": None, "finish": None,
        })
        self.assertEqual(data["unmatched"],
                         [{"set_name": "Mystery", "language": "English",
                           "reason": "no TCGdex set found"}])

    def html_page(self, *flags, rows=None):
        export = write_export(rows or [("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1),
                                       ("Ivysaur", "Mega Evolution", "002", "English", 1),
                                       ("Pikachu", "Mega Evolution", "TG01", "English", 1),
                                       ("X", "Mystery", "5", "English", 1)])
        try:
            with tempfile.TemporaryDirectory() as d:
                out, out_html = os.path.join(d, "missing.csv"), os.path.join(d, "missing.html")
                with patch("binder_cover._fetch_json", side_effect=fake_fetch), \
                        redirect_stdout(io.StringIO()):
                    missing_cards.main(["--csv", export, "--out", out, "--html", out_html,
                                        "--min-complete", "50", *flags])
                with open(os.path.join(d, "spares.csv"), encoding="utf-8-sig") as f:
                    self.spares = list(csv.DictReader(f))
                with open(os.path.join(d, "pages", "spares.html"), encoding="utf-8") as f:
                    self.spares_page = f.read()
                with open(out_html, encoding="utf-8") as f:
                    return f.read()
        finally:
            os.unlink(export)

    def test_html_overview(self):
        page = self.html_page()
        # me01 (2/3) and M2a (1/3, under --min-complete) both get tiles,
        # under their series.
        self.assertIn("me01 · 2/3 owned", page)
        self.assertIn('<span class="chip">1 missing</span>', page)
        self.assertIn("M2a · 1/3 owned", page)
        self.assertEqual(page.count("<h3>Mega Evolution <span>1 set(s)</span></h3>"), 2)
        # English (2 owned) comes before Japanese (1 owned).
        self.assertLess(page.index("<h2>English</h2>"), page.index("<h2>Japanese</h2>"))
        # Totals cover both sets: 3/6 owned, 3 missing.
        self.assertIn("<b>3/6</b><span>cards owned</span>", page)
        # A missing tile per language, in section order.
        self.assertIn("<b>1</b><span>English cards missing</span></div>"
                      '<div class="stat"><b>2</b><span>Japanese cards missing</span>', page)
        self.assertNotIn("<span>cards missing</span>", page)
        self.assertIn("Mystery (English): no TCGdex set found", page)
        # Pictures wait for the checkbox: data-src, not src.
        self.assertIn('id="pics"', page)
        self.assertNotIn("<img src=", page)

    def test_html_shows_each_missing_cards_rarity(self):
        page = self.html_page()
        # M2a-003's rarity is drawn on its picture, as the code a Japanese
        # card prints, full name on hover; M2a-002 has none on TCGdex
        # ("None"), so no badge.
        self.assertIn('<span class="rarity r-sar" title="Special Art Rare">SAR</span></a>',
                      page)
        self.assertEqual(page.count('<span class="rarity '), 1)

    def test_html_hides_sets_under_the_cut_off(self):
        page = self.html_page("--html-min-complete", "50")
        # M2a (33%) is left out, and with it the Japanese section and its
        # cards from the totals.
        self.assertNotIn("M2a · 1/3 owned", page)
        self.assertNotIn("<h2>Japanese</h2>", page)
        self.assertIn("<b>2/3</b><span>cards owned</span>", page)

    def test_html_hides_the_sets_asked_for(self):
        page = self.html_page("--html-hide", "m2A")
        self.assertNotIn("M2a · 1/3 owned", page)
        self.assertIn("<b>2/3</b><span>cards owned</span>", page)

    def test_html_hides_mega_promos_by_default(self):
        promos = {"set_id": "M-P", "owned_count": 27, "total": 132}
        hide = missing_cards.build_arg_parser().parse_args(["--csv", "x.csv"]).html_hide
        self.assertFalse(missing_cards.on_overview(promos, 10, hide))
        self.assertTrue(missing_cards.on_overview(promos, 10))
        self.assertTrue(missing_cards.on_overview(dict(promos, set_id="M2a"), 10, hide))

    def test_html_marks_ordered_cards(self):
        with tempfile.TemporaryDirectory() as d:
            ordered = os.path.join(d, "ordered.txt")
            with open(ordered, "w", encoding="utf-8") as f:
                f.write("me01-001 | 2026-10-01 | Cardmarket | 123\n"
                        "M2a-002 | 2026-10-02\n")
            page = self.html_page("--ordered", ordered)
        self.assertIn('title="Ordered from Cardmarket"', page)
        self.assertIn('title="Ordered"', page)
        self.assertEqual(page.count('<li class="card ordered"'), 2)
        self.assertIn('<span class="chip ord">1 ordered</span>', page)
        self.assertIn('<div class="stat ordered"><b>2</b><span>cards ordered</span></div>', page)
        self.assertIn('<span class="ord">Ordered</span>', page)
        # Without an ordered.txt, nothing is marked.
        with tempfile.TemporaryDirectory() as d:
            page = self.html_page("--ordered", os.path.join(d, "ordered.txt"))
        self.assertNotIn("card ordered", page)
        self.assertNotIn("chip ord", page)
        self.assertNotIn("stat ordered", page)
        self.assertNotIn('class="ord"', page)

    def test_html_has_prices_from_the_last_search(self):
        page = self.html_page()
        # Each card carries its id for the page's script to put prices on,
        # and the prices block is there even with no price_search.py CSVs.
        self.assertIn('<li class="card" data-id="M2a-003">', page)
        self.assertIn('<script id="card-prices" type="application/json">', page)
        self.assertIn('id="prices" checked', page)

    def test_html_and_csv_list_spares(self):
        page = self.html_page(rows=[("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 3),
                                    ("Ivysaur", "Mega Evolution", "002", "English", 2),
                                    ("Pikachu", "Mega Evolution", "TG01", "English", 1)])
        # Spares from every set, M2a's too though it's under --min-complete.
        self.assertEqual([(r["TCGdex Card ID"], r["English Name"], r["Spares"], r["Purchase Price"])
                          for r in self.spares],
                         [("me01-002", "Ivysaur", "1", "1.00"), ("M2a-001", "", "2", "1.00")])
        # The overview links to the spares page instead of listing them.
        self.assertIn('<a class="stat" href="spares.html"><b>3</b><span>spares →</span></a>', page)
        self.assertNotIn('id="spares"', page)
        self.assertEqual([r["Base Set"] for r in self.spares], ["", ""])
        # The spares page lists both, linking back to the overview.
        self.assertIn('<nav class="site-nav"', self.spares_page)
        self.assertEqual(self.spares_page.count("<tr class="), 2)
        self.assertEqual(self.spares[1]["Picture"],
                         "https://images.scrydex.com/pokemon/m2a_ja-1/medium")
        # No spares, no spares tile (the bar still links every page).
        self.assertNotIn("spares →", self.html_page())
        self.assertEqual(self.spares, [])

    def test_spares_min_price_flag(self):
        page = self.html_page("--spares-min-price", "2.5",
                              rows=[("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 2)])
        self.assertIn("worth £2.50 or less", self.spares_page)

    def test_card_images(self):
        ja = {"tcgdex_lang": "ja", "set_id": "M2a"}
        en = {"tcgdex_lang": "en", "set_id": "me01"}
        self.assertEqual(missing_cards.card_images(ja, {"localId": "010"}),
                         ("https://images.scrydex.com/pokemon/m2a_ja-10/medium",
                          "https://images.scrydex.com/pokemon/m2a_ja-10/large"))
        self.assertEqual(missing_cards.card_images(en, {"localId": "001",
                                                        "image": "https://a/en/me/me01/001"}),
                         ("https://a/en/me/me01/001/low.webp",
                          "https://a/en/me/me01/001/high.webp"))
        self.assertEqual(missing_cards.card_images(en, {"localId": "001"}), (None, None))

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_arrived_orders_move_out_of_ordered_txt(self, _):
        # Own M2a 001 and me01 002. On order: one of each that arrived, one
        # still missing, one from a set not in the collection and a name line.
        export = write_export([("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1),
                               ("Ivysaur", "Mega Evolution", "002", "English", 1)])
        with tempfile.TemporaryDirectory() as d:
            ordered = os.path.join(d, "ordered.txt")
            with open(ordered, "w", encoding="utf-8") as f:
                f.write("# on order\n"
                        "M2a-001 | 2026-09-20 | Japan2UK | #1001 | Bulbasaur\n"
                        "M2a-003 | 2026-09-20 | Japan2UK | #1001 | Mega Venusaur ex\n"
                        "me01-002 | 2026-09-21 | Cardmarket | 555\n"
                        "sv08-010 | 2026-09-21 | Cardmarket | 555\n"
                        "1 Switch (Black Bolt)\n")
            log = io.StringIO()
            with redirect_stdout(log):
                missing_cards.main(["--csv", export, "--out", os.path.join(d, "out.csv"),
                                    "--min-complete", "90", "--ordered", ordered])
            with open(ordered, encoding="utf-8") as f:
                left = f.read()
            with open(os.path.join(d, "ordered_arrived.txt"), encoding="utf-8") as f:
                arrived = f.read().splitlines()
        os.unlink(export)
        # M2a is only 33% complete, under --min-complete, but still checked.
        self.assertEqual(left, "# on order\n"
                               "M2a-003 | 2026-09-20 | Japan2UK | #1001 | Mega Venusaur ex\n"
                               "sv08-010 | 2026-09-21 | Cardmarket | 555\n"
                               "1 Switch (Black Bolt)\n")
        self.assertEqual([a.rsplit(" | arrived ", 1)[0] for a in arrived],
                         ["M2a-001 | 2026-09-20 | Japan2UK | #1001 | Bulbasaur",
                          "me01-002 | 2026-09-21 | Cardmarket | 555"])
        self.assertIn("2 ordered card(s) now in the collection", log.getvalue())
        self.assertIn("1 line(s)", log.getvalue())

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_keep_ordered_leaves_the_file_alone(self, _):
        export = write_export([("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1)])
        with tempfile.TemporaryDirectory() as d:
            ordered = os.path.join(d, "ordered.txt")
            with open(ordered, "w", encoding="utf-8") as f:
                f.write("M2a-001\n")
            with redirect_stdout(io.StringIO()):
                missing_cards.main(["--csv", export, "--out", os.path.join(d, "out.csv"),
                                    "--ordered", ordered, "--keep-ordered"])
            with open(ordered, encoding="utf-8") as f:
                self.assertEqual(f.read(), "M2a-001\n")
            self.assertFalse(os.path.exists(os.path.join(d, "ordered_arrived.txt")))
        os.unlink(export)

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_default_threshold_leaves_out_incomplete_sets(self, _):
        # Own 2/3 of M2a (67%) and 3/3 would be complete; the default 70%
        # threshold keeps only sets at or above it.
        export = write_export([
            ("A", "MEGA Dream ex", "001", "Japanese", 1),
            ("B", "MEGA Dream ex", "002", "Japanese", 1),
            ("C", "Mega Evolution", "001", "English", 1),
            ("D", "Mega Evolution", "002", "English", 1),
            ("E", "Mega Evolution", "TG01", "English", 1),
        ])
        out = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        out_json = tempfile.NamedTemporaryFile(suffix=".json", delete=False).name
        stdout = io.StringIO()
        try:
            with redirect_stdout(stdout):
                missing_cards.main(["--csv", export, "--out", out, "--json", out_json])
            with open(out_json, encoding="utf-8") as f:
                import json
                data = json.load(f)
        finally:
            for p in (export, out, out_json):
                os.unlink(p)
        self.assertEqual(data["min_complete"], 70)
        self.assertEqual([s["set_id"] for s in data["sets"]], ["me01"])
        self.assertEqual(data["sets"][0]["missing"], [])
        self.assertEqual([(b["set_id"], b["percent_complete"]) for b in data["below_threshold"]],
                         [("M2a", 66.7)])
        self.assertIn("Left out 1 set(s) under 70% complete: MEGA Dream ex (67%)",
                      stdout.getvalue())

    def test_threshold_boundary_is_inclusive(self):
        results = [{"owned_count": 3, "total": 4}, {"owned_count": 2, "total": 4},
                   {"owned_count": 0, "total": 0}]
        kept, below = missing_cards.apply_threshold(results, 75)
        self.assertEqual(kept, [results[0]])
        self.assertEqual(below, results[1:])

    def test_threshold_out_of_range_exits(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), \
                patch("sys.stderr", io.StringIO()):
            missing_cards.main(["--csv", "x.csv", "--min-complete", "150"])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_english_names_in_csv_and_report(self, _):
        export = write_export([("X", "Mega Evolution", "002", "English", 1)])
        with open(export, "a", encoding="utf-8") as f:
            f.write("Y,MEGA Dream ex,,999,Japanese,,,,1.00,1,,C,\n")
        out = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        stdout = io.StringIO()
        try:
            with redirect_stdout(stdout):
                missing_cards.main(["--csv", export, "--out", out, "--min-complete", "0"])
            with open(out, newline="", encoding="utf-8-sig") as f:
                rows = {r["TCGdex Card ID"]: r["English Name"] for r in csv.DictReader(f)}
        finally:
            os.unlink(export)
            os.unlink(out)
        self.assertEqual(rows, {
            "M2a-001": "",                  # no Cardmarket product on TCGdex
            "M2a-002": "Ivysaur",           # " [Leech Seed]" suffix dropped
            "M2a-003": "Mega Venusaur ex",
            "me01-001": "Bulbasaur",        # English sets use their own name
            "me01-TG01": "Pikachu",
        })
        self.assertIn("#003      メガフシギバナex (Mega Venusaur ex)", stdout.getvalue())
        self.assertIn("#001      Bulbasaur\n", stdout.getvalue())

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_no_english_names_skips_lookups(self, mock_fetch):
        export = write_export([("A", "MEGA Dream ex", "001", "Japanese", 1)])
        out = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        try:
            with redirect_stdout(io.StringIO()):
                missing_cards.main(["--csv", export, "--out", out, "--min-complete", "0",
                                    "--no-english-names", "--no-rarities"])
        finally:
            os.unlink(export)
            os.unlink(out)
        urls = [c.args[0] for c in mock_fetch.call_args_list]
        self.assertFalse([u for u in urls if "/cards/" in u or "cardmarket" in u])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_cardmarket_download_failure_leaves_names_blank(self, mock_fetch):
        def no_cardmarket(url, verbose=False):
            return None if "cardmarket" in url else fake_fetch(url)
        mock_fetch.side_effect = no_cardmarket
        results = [{"tcgdex_lang": "ja", "missing": [{"id": "M2a-002", "name": "フシギソウ"}]}]
        with redirect_stdout(io.StringIO()):
            missing_cards.add_english_names(results)
        self.assertIsNone(results[0]["missing"][0]["name_en"])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_names_found_are_cached_and_not_looked_up_again(self, mock_fetch):
        def cards():
            return [{"tcgdex_lang": "ja", "missing": [{"id": "M2a-001", "name": "a"},
                                                     {"id": "M2a-002", "name": "フシギソウ"}]}]
        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, "names.json")
            with redirect_stdout(io.StringIO()):
                missing_cards.add_english_names(cards(), cache)
            with open(cache, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"ja/M2a-002": "Ivysaur"})
            mock_fetch.reset_mock()
            results = cards()
            with redirect_stdout(io.StringIO()):
                missing_cards.add_english_names(results, cache)
        self.assertEqual([c["name_en"] for c in results[0]["missing"]], [None, "Ivysaur"])
        # Only the card with no name yet is tried again.
        cards_fetched = [c.args[0].rsplit("/", 1)[1] for c in mock_fetch.call_args_list
                         if "/cards/" in c.args[0]]
        self.assertEqual(cards_fetched, ["M2a-001"])

    @patch("binder_cover._fetch_json", side_effect=fake_fetch)
    def test_rarities_found_are_cached_and_not_looked_up_again(self, mock_fetch):
        def cards():
            return [{"tcgdex_lang": "ja", "missing": [{"id": "M2a-002"}, {"id": "M2a-003"}]}]
        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, "rarities.json")
            with redirect_stdout(io.StringIO()):
                missing_cards.add_rarities(cards(), cache)
            with open(cache, encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"ja/M2a-003": "Special illustration rare"})
            mock_fetch.reset_mock()
            results = cards()
            with redirect_stdout(io.StringIO()):
                missing_cards.add_rarities(results, cache)
        self.assertEqual([c["rarity"] for c in results[0]["missing"]],
                         [None, "Special illustration rare"])
        # Only the card TCGdex had no rarity for is tried again.
        self.assertEqual([c.args[0].rsplit("/", 1)[1] for c in mock_fetch.call_args_list],
                         ["M2a-002"])

    def test_rarity_badge(self):
        badge = rarity.rarity_badge
        self.assertEqual(badge(None), "")
        self.assertEqual(badge("Common"), '<span class="rarity r-c" title="Common">●</span>')
        self.assertIn('class="rarity r-rr"', badge("Double rare"))
        # No symbol of its own: binder_cover's short code.
        self.assertIn('title="ACE SPEC Rare">ACE<', badge("ACE SPEC Rare"))
        self.assertIn(">CSR<", badge("Character Super Rare"))
        # Japanese cards: the code printed on them, coloured the same.
        self.assertEqual(badge("Common", "ja"), '<span class="rarity r-c" title="Common">C</span>')
        self.assertIn('class="rarity r-ar" title="Art Rare">AR<',
                      badge("Illustration rare", "ja", "SV2a"))
        self.assertIn(">SR<", badge("Ultra Rare", "ja", "SV2a"))
        self.assertIn(">UR<", badge("Mega Hyper Rare", "ja", "SV2a"))
        self.assertIn(">MUR<", badge("Mega Hyper Rare", "ja", "M2a"))
        self.assertIn(">BWR<", badge("Black White Rare", "ja", "SV11B"))
        # Japanese "Secret Rare"s print SR, so look like the "Ultra Rare" SRs.
        self.assertIn('class="rarity r-sr" title="Super Rare">SR<',
                      badge("Secret Rare", "ja", "M1S", "078"))
        self.assertIn('class="rarity r-ur"', badge("Secret Rare"))
        # A rarity with no colour of its own gets the plain badge.
        self.assertEqual(badge("Amazing Rare"), '<span class="rarity" title="Amazing Rare">AMZ</span>')
        self.assertIn('class="rarity r-rgb" title="RGB Rare">G/RGB<',
                      badge("RGB Rare", "ja", "M6a", "G"))
        self.assertIn('class="rarity r-fur" title="Futuristic Rare">FUR<',
                      badge("Futuristic Rare", "ja", "M6a", "134"))
        self.assertIn('class="rarity r-cc" title="Classic Collection">CC<',
                      badge("Classic Collection", "ja", "M6a", "136"))

    def test_cardmarket_name_cleanup(self):
        clean = missing_cards._cardmarket_base_name
        self.assertEqual(clean("Tangela [Poison Powder | Hook]"), "Tangela")
        self.assertEqual(clean("AZ's Tranquility"), "AZ's Tranquility")
        self.assertEqual(clean("Basic Fire [Holo] Energy"), "Basic Fire Energy")
        self.assertEqual(clean("Pikachu (Top Deck)"), "Pikachu (Top Deck)")
        self.assertEqual(clean(None), "")

    def test_bad_map_flag_exits(self):
        export = write_export([("Bulbasaur", "MEGA Dream ex", "001", "Japanese", 1)])
        try:
            with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()):
                missing_cards.main(["--csv", export, "--map", "no-equals-sign"])
        finally:
            os.unlink(export)

    def test_seeded_set_map_loads(self):
        set_map = missing_cards.load_set_map(missing_cards.DEFAULT_SET_MAP)
        self.assertEqual(missing_cards.mapped_code(set_map, "mega dream ex", "Japanese"), "M2a")


if __name__ == "__main__":
    unittest.main()
