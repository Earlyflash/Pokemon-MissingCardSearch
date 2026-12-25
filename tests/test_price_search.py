import argparse
import csv
import gzip
import html.parser
import io
import json
import os
import socket
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from email.message import Message
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import marketplaces  # noqa: E402
import price_search  # noqa: E402
from marketplaces.base import (MATCH_LIKELY, MATCH_UNCERTAIN, Marketplace,  # noqa: E402
                               MissingCard, Offer, SearchContext)

MISSING = {
    "sets": [
        {"set_id": "M2a", "set_name": "MEGA Dream ex", "language": "Japanese", "tcgdex_lang": "ja",
         "total": 3, "owned": 1, "missing": [
             {"card_id": "M2a-002", "set_id": "M2a", "set_name": "MEGA Dream ex", "local_id": "002",
              "name": "フシギソウ", "language": "Japanese", "tcgdex_lang": "ja",
              "rarity": None, "finish": None},
             {"card_id": "M2a-003", "set_id": "M2a", "set_name": "MEGA Dream ex", "local_id": "003",
              "name": "メガフシギバナex", "language": "Japanese", "tcgdex_lang": "ja",
              "rarity": None, "finish": None},
         ]},
        {"set_id": "me01", "set_name": "Mega Evolution", "language": "English", "tcgdex_lang": "en",
         "total": 3, "owned": 2, "missing": [
             {"card_id": "me01-001", "set_id": "me01", "set_name": "Mega Evolution",
              "local_id": "001", "name": "Bulbasaur", "language": "English", "tcgdex_lang": "en",
              "rarity": None, "finish": None},
         ]},
        {"set_id": "sv08", "set_name": "Surging Sparks", "language": "English", "tcgdex_lang": "en",
         "total": 1, "owned": 1, "missing": []},
    ],
    "unmatched": [],
}

# Offers the fake marketplaces return, by card id.
JP_SHOP_STOCK = {
    "M2a-002": [("500", "JPY", "NM"), ("300", "JPY", "LP")],
    "M2a-003": [("9000", "JPY", "NM")],
}
EU_SHOP_STOCK = {
    "M2a-002": [("1.50", "EUR", None)],
    "me01-001": [("0.20", "EUR", "NM")],
}
RATES = {("JPY", "GBP"): Decimal("0.005"), ("EUR", "GBP"): Decimal("0.85")}


def offers_from(stock, card, match="exact"):
    return [Offer(marketplace="", card_id=card.card_id, url=f"https://shop.example/{card.card_id}",
                  price=Decimal(p), currency=cur, condition=cond, match=match,
                  title=f"{card.name} {card.local_id}")
            for p, cur, cond in stock.get(card.card_id, [])]


class JapanShop(Marketplace):
    id, name, languages, min_interval = "jpshop", "Japan Shop", {"ja"}, 0

    def search(self, card, ctx):
        return offers_from(JP_SHOP_STOCK, card)


class EuroShop(Marketplace):
    id, name, min_interval = "euroshop", "Euro Shop", 0

    def search_set(self, cards, ctx):
        return [o for c in cards for o in offers_from(EU_SHOP_STOCK, c)]


class PriceGuide(Marketplace):
    id, name, min_interval, price_guide = "guide", "Price Guide", 0, True

    def search(self, card, ctx):
        return offers_from({"me01-001": [("0.05", "EUR", None)],
                            "M2a-003": [("40", "EUR", None)]}, card)


class KeyedShop(Marketplace):
    id, name, needs = "keyed", "Keyed Shop", ("KEYED_SHOP_TOKEN",)

    def search(self, card, ctx):
        return []


def write_json(data):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(data, f, ensure_ascii=False)
    f.close()
    return f.name


def ctx_for(plugin):
    return SearchContext(plugin, progress_stream=io.StringIO())


class LoadMissingTests(unittest.TestCase):
    def setUp(self):
        self.path = write_json(MISSING)

    def test_groups_by_set_and_skips_sets_with_nothing_missing(self):
        groups = price_search.load_missing(self.path)
        self.assertEqual([s["set_id"] for s, _ in groups], ["M2a", "me01"])
        self.assertEqual(groups[0][1][0], MissingCard(
            card_id="M2a-002", set_id="M2a", set_name="MEGA Dream ex", local_id="002",
            name="フシギソウ", language="Japanese", tcgdex_lang="ja"))

    def test_set_filter_matches_name_or_id(self):
        self.assertEqual([s["set_id"] for s, _ in price_search.load_missing(self.path, ["me01"])],
                         ["me01"])
        self.assertEqual([s["set_id"] for s, _ in
                          price_search.load_missing(self.path, ["mega dream ex"])], ["M2a"])


class LoadMissingCsvTests(unittest.TestCase):
    def write_csv(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8-sig",
                                        newline="")
        f.write(text)
        f.close()
        return f.name

    def test_missing_cards_csv_loads_like_the_json(self):
        path = self.write_csv(
            "Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID\r\n"
            "MEGA Dream ex,M2a,Japanese,002,フシギソウ,M2a-002\r\n"
            "MEGA Dream ex,M2a,Japanese,003,メガフシギバナex,M2a-003\r\n"
            "Mega Evolution,me01,English,001,Bulbasaur,me01-001\r\n")
        from_csv = price_search.load_missing(path)
        from_json = price_search.load_missing(write_json(MISSING))
        self.assertEqual([cards for _, cards in from_csv], [cards for _, cards in from_json])
        self.assertEqual([(s["set_id"], s["language"]) for s, _ in from_csv],
                         [("M2a", "Japanese"), ("me01", "English")])

    def test_english_name_column_is_read(self):
        path = self.write_csv(
            "Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID,English Name\r\n"
            "MEGA Dream ex,M2a,Japanese,002,フシギソウ,M2a-002,Ivysaur\r\n"
            "MEGA Dream ex,M2a,Japanese,003,メガフシギバナex,M2a-003,\r\n")
        cards = price_search.load_missing(path)[0][1]
        self.assertEqual([c.name_en for c in cards], ["Ivysaur", None])

    def test_finish_column_is_read(self):
        path = self.write_csv(
            "Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID,English Name,Finish\r\n"
            "MEGA Dream ex,M2a,Japanese,032,コダック,M2a-032,Psyduck,Normal\r\n"
            "MEGA Dream ex,M2a,Japanese,032,コダック,M2a-032,Psyduck,Energy Reverse Holo\r\n"
            "MEGA Dream ex,M2a,Japanese,033,コダック,M2a-033,Golduck,Love Ball Reverse Holo\r\n"
            "MEGA Dream ex,M2a,Japanese,034,X,M2a-034,X,\r\n")
        cards = price_search.load_missing(path)[0][1]
        self.assertEqual([c.finish for c in cards], ["normal", "energy", "ball", None])

    def test_other_csv_gives_a_clear_error(self):
        path = self.write_csv("Product Name,Set Name\r\nPikachu,Base Set\r\n")
        with self.assertRaises(SystemExit) as e:
            price_search.load_missing(path)
        self.assertIn("missing_cards.csv", str(e.exception))


class SelectPluginsTests(unittest.TestCase):
    available = {"jpshop": JapanShop(), "keyed": KeyedShop()}

    def test_plugins_missing_settings_are_skipped(self):
        chosen, skipped = price_search.select_plugins(self.available, [], environ={})
        self.assertEqual([p.id for p in chosen], ["jpshop"])
        self.assertIn("KEYED_SHOP_TOKEN", skipped["keyed"])

    def test_plugins_with_settings_run(self):
        chosen, _ = price_search.select_plugins(self.available, ["keyed"],
                                                environ={"KEYED_SHOP_TOKEN": "x"})
        self.assertEqual([p.id for p in chosen], ["keyed"])

    def test_unknown_marketplace_exits(self):
        with self.assertRaises(SystemExit):
            price_search.select_plugins(self.available, ["nope"], environ={})


class RunPluginTests(unittest.TestCase):
    def setUp(self):
        self.groups = price_search.load_missing(write_json(MISSING))

    def test_cards_only_go_to_plugins_that_sell_their_language(self):
        seen = []

        class Recorder(JapanShop):
            def search(self, card, ctx):
                seen.append(card.card_id)
                return []

        price_search.run_plugin(Recorder(), self.groups, ctx_for(Recorder()))
        self.assertEqual(seen, ["M2a-002", "M2a-003"])

    def test_one_card_failing_keeps_the_rest(self):
        class Flaky(JapanShop):
            def search(self, card, ctx):
                if card.card_id == "M2a-002":
                    raise RuntimeError("boom")
                return super().search(card, ctx)

        with redirect_stdout(io.StringIO()):
            offers, failures = price_search.run_plugin(Flaky(), self.groups, ctx_for(Flaky()))
        self.assertEqual([o.card_id for _, o in offers], ["M2a-003"])
        self.assertEqual(failures, 0)

    def test_a_failing_set_is_counted_and_others_still_searched(self):
        class Broken(EuroShop):
            def search_set(self, cards, ctx):
                if cards[0].set_id == "M2a":
                    raise RuntimeError("site down")
                return super().search_set(cards, ctx)

        with redirect_stdout(io.StringIO()):
            offers, failures = price_search.run_plugin(Broken(), self.groups, ctx_for(Broken()))
        self.assertEqual([o.card_id for _, o in offers], ["me01-001"])
        self.assertEqual(failures, 1)

    def test_offers_for_cards_not_asked_about_are_dropped(self):
        class Stray(EuroShop):
            def search_set(self, cards, ctx):
                return [Offer("", "zzz-999", "u", Decimal(1), "GBP"),
                        Offer("", cards[0].card_id, "u", Decimal(1), "GBP", match="maybe")]

        with redirect_stdout(io.StringIO()):
            offers, _ = price_search.run_plugin(Stray(), self.groups, ctx_for(Stray()))
        self.assertEqual(offers, [])

    def test_marketplace_id_is_stamped_on_offers(self):
        offers, _ = price_search.run_plugin(EuroShop(), self.groups, ctx_for(EuroShop()))
        self.assertEqual({o.marketplace for _, o in offers}, {"euroshop"})


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.groups = price_search.load_missing(write_json(MISSING))

    def rank(self, offers, rates=None, **kw):
        rates = rates if rates is not None else {"GBP": Decimal(1), "JPY": Decimal("0.005"),
                                                 "EUR": Decimal("0.85")}
        return price_search.rank_offers(self.groups, offers, rates, **kw)

    def test_cheapest_first_in_one_currency(self):
        card = self.groups[0][1][0]
        offers = [(0, o) for o in offers_from(JP_SHOP_STOCK, card) + offers_from(EU_SHOP_STOCK, card)]
        ranked = self.rank(offers)[(0, "M2a-002")]
        self.assertEqual([p for p, _ in ranked], [Decimal("1.28"), Decimal("1.50"), Decimal("2.50")])

    def test_uncertain_matches_left_out_unless_asked_for(self):
        card = self.groups[1][1][0]
        offers = [(1, o) for o in offers_from(EU_SHOP_STOCK, card, match=MATCH_UNCERTAIN)]
        self.assertEqual(self.rank(offers)[(1, "me01-001")], [])
        self.assertEqual(len(self.rank(offers, include_uncertain=True)[(1, "me01-001")]), 1)
        likely = [(1, o) for o in offers_from(EU_SHOP_STOCK, card, match=MATCH_LIKELY)]
        self.assertEqual(len(self.rank(likely)[(1, "me01-001")]), 1)

    def test_unconvertible_currency_is_listed_last(self):
        card = self.groups[0][1][0]
        offers = [(0, o) for o in offers_from(JP_SHOP_STOCK, card) + offers_from(EU_SHOP_STOCK, card)]
        ranked = self.rank(offers, rates={"GBP": Decimal(1), "JPY": Decimal("0.005")})[(0, "M2a-002")]
        self.assertEqual(ranked[-1][0], None)
        self.assertEqual(ranked[-1][1].currency, "EUR")

    def test_same_card_id_in_two_collections_stays_separate(self):
        card = self.groups[1][1][0]
        german = dict(MISSING["sets"][1], language="German")
        groups = self.groups + [(german, [card])]
        offer = offers_from(EU_SHOP_STOCK, card)[0]
        ranked = price_search.rank_offers(groups, [(2, offer)], {"EUR": Decimal("0.85")})
        self.assertEqual(ranked[(1, "me01-001")], [])
        self.assertEqual(len(ranked[(2, "me01-001")]), 1)

    def test_graded_copies_compete_on_price(self):
        card = self.groups[1][1][0]
        raw = Offer("x", card.card_id, "u1", Decimal("5.00"), "GBP")
        slab = Offer("x", card.card_id, "u2", Decimal("2.00"), "GBP", grade="PSA 9")
        ranked = self.rank([(1, raw), (1, slab)])[(1, "me01-001")]
        self.assertEqual([o.url for _, o in ranked], ["u2", "u1"])

    def test_rate_failures_are_reported_not_fatal(self):
        def fetch(src, dst):
            if src == "EUR":
                raise OSError("offline")
            return RATES[(src, dst)]

        with redirect_stdout(io.StringIO()) as out:
            rates = price_search.exchange_rates({"JPY", "EUR", "GBP"}, "GBP", fetch=fetch)
        self.assertEqual(rates, {"GBP": Decimal(1), "JPY": Decimal("0.005")})
        self.assertIn("EUR", out.getvalue())


class MainTests(unittest.TestCase):
    def run_main(self, *extra, plugins=None, guide_csv=None, html_out=None, missing=MISSING,
                 env_file=os.devnull, ordered=os.devnull, binder=None):
        out_csv = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        html_out = html_out or tempfile.NamedTemporaryFile(suffix=".html", delete=False).name
        guide_csv = guide_csv or tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        plugins = plugins or {"jpshop": JapanShop(), "euroshop": EuroShop(), "keyed": KeyedShop()}
        # No binder card list unless the test gives one: the temp folder is shared.
        binder = binder or (os.path.join(tempfile.gettempdir(), "no-such-binder_cards.csv"),
                            os.path.join(tempfile.gettempdir(), "no-such-binder_prices.csv"))
        with patch.object(marketplaces, "discover", return_value=plugins), \
                patch.object(price_search, "binder_paths", return_value=binder), \
                patch.object(price_search, "fetch_rate", side_effect=lambda s, d: RATES[(s, d)]), \
                patch.dict(os.environ, {}, clear=False), redirect_stdout(io.StringIO()) as out, \
                redirect_stderr(io.StringIO()) as err:
            os.environ.pop("KEYED_SHOP_TOKEN", None)
            price_search.main([write_json(missing), "--out", out_csv, "--guide-out", guide_csv,
                               "--html-out", html_out, "--no-cache", "--env-file", env_file,
                               "--ordered", ordered, *extra])
        self.progress = err.getvalue()
        with open(out_csv, encoding="utf-8") as f:
            return list(csv.DictReader(f)), out.getvalue()

    def test_reports_each_marketplace_on_stderr_not_stdout(self):
        _, out = self.run_main()
        self.assertIn("[jpshop] started: 1 set(s) to search", self.progress)
        self.assertIn("[jpshop] set 1/1 MEGA Dream ex: 3 offer(s)", self.progress)
        self.assertIn("[euroshop] set 2/2 Mega Evolution: 1 offer(s)", self.progress)
        self.assertRegex(self.progress, r"\[\w+\] done in \d+s: .*\(1/2 finished; still waiting on \w+\)")
        self.assertRegex(self.progress, r"\(2/2 finished\)")
        self.assertNotIn("started:", out)
        self.assertNotIn("finished", out)

    def test_writes_every_offer_cheapest_first(self):
        rows, out = self.run_main()
        self.assertEqual([(r["TCGdex Card ID"], r["Marketplace"], r["Price (GBP)"]) for r in rows], [
            ("M2a-002", "euroshop", "1.28"),
            ("M2a-002", "jpshop", "1.50"),
            ("M2a-002", "jpshop", "2.50"),
            ("M2a-003", "jpshop", "45.00"),
            ("me01-001", "euroshop", "0.17"),
        ])
        self.assertIn("3/3 missing card(s) found for sale", out)
        self.assertIn("GBP 46.45", out)
        self.assertIn("keyed: skipped (needs KEYED_SHOP_TOKEN set)", out)
        # The cheapest listing's link is printed under each card.
        self.assertIn("https://shop.example/M2a-003", out)

    def test_cheapest_only(self):
        rows, _ = self.run_main("--cheapest-only")
        self.assertEqual([(r["TCGdex Card ID"], r["Price (GBP)"], r["Listed Price"],
                           r["Listed Currency"]) for r in rows],
                         [("M2a-002", "1.28", "1.50", "EUR"), ("M2a-003", "45.00", "9000", "JPY"),
                          ("me01-001", "0.17", "0.20", "EUR")])

    def test_price_guides_are_reported_and_written_separately(self):
        guide_csv = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        plugins = {"jpshop": JapanShop(), "euroshop": EuroShop(), "guide": PriceGuide()}
        rows, out = self.run_main(plugins=plugins, guide_csv=guide_csv)
        # The guide's cheaper prices don't displace real listings or change the totals.
        self.assertEqual({r["Marketplace"] for r in rows}, {"jpshop", "euroshop"})
        self.assertIn("GBP 46.45", out)
        with open(guide_csv, encoding="utf-8") as f:
            guide_rows = list(csv.DictReader(f))
        self.assertEqual([(r["TCGdex Card ID"], r["Marketplace"], r["Price (GBP)"]) for r in guide_rows],
                         [("M2a-003", "guide", "34.00"), ("me01-001", "guide", "0.04")])
        self.assertIn("Price guides:", out)
        self.assertIn("1/1 missing card(s) priced, together GBP 0.04", out)

    def test_price_guide_on_its_own_skips_the_offer_report(self):
        guide_csv = tempfile.NamedTemporaryFile(suffix=".csv", delete=False).name
        _, out = self.run_main("--marketplace", "guide", guide_csv=guide_csv,
                               plugins={"guide": PriceGuide()})
        self.assertNotIn("found for sale", out)
        self.assertIn("Wrote 2 price guide price(s)", out)

    def test_spares_are_priced_by_pulseapi_with_its_search_context(self):
        seen = []

        class Pulse(PriceGuide):
            id, name = "pulseapi", "PulseAPI"

            def search_set(self, cards, ctx):
                seen.append((ctx, [c.card_id for c in cards]))
                return [Offer(marketplace="", card_id=c.card_id, url="p", price=Decimal("2.5"),
                              currency="GBP", title="UK market price") for c in cards]

        with tempfile.TemporaryDirectory() as d:
            spares, spare_prices = os.path.join(d, "spares.csv"), os.path.join(d, "sp.csv")
            with open(spares, "w", encoding="utf-8-sig", newline="") as f:
                f.write("Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID,"
                        "English Name,Finish,Spares,Purchase Price\n"
                        "MEGA Dream ex,M2a,Japanese,001,フシギダネ,M2a-001,Bulbasaur,,2,1.00\n"
                        "MEGA Dream ex,M2a,Japanese,001,フシギダネ,M2a-001,Bulbasaur,"
                        "Energy Reverse Holofoil,1,\n")
            _, out = self.run_main("--spares", spares, "--spare-prices-out", spare_prices,
                                   plugins={"pulseapi": Pulse()})
            with open(spare_prices, encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            # The spares page in pages/ next to spares.csv is rebuilt with the prices.
            with open(os.path.join(d, "pages", "spares.html"), encoding="utf-8") as f:
                self.assertIn('<td class="num value">£5.00</td>', f.read())
        # The missing cards' search, then the spares with the same context;
        # the reverse holo isn't priced, as PulseAPI's price is the plain print's.
        self.assertEqual([ids for _, ids in seen], [["M2a-002", "M2a-003"], ["me01-001"], ["M2a-001"]])
        self.assertIs(seen[0][0], seen[2][0])
        self.assertEqual([(r["TCGdex Card ID"], r["Marketplace"], r["Price (GBP)"]) for r in rows],
                         [("M2a-001", "pulseapi", "2.50")])
        self.assertIn("Pricing 1 spare card(s) with PulseAPI", out)

    def test_binder_cards_are_priced_by_pulseapi_and_cardmarket(self):
        class Pulse(PriceGuide):
            id, name = "pulseapi", "PulseAPI"

            def search_set(self, cards, ctx):
                return [Offer(marketplace="", card_id=c.card_id, url="p", price=Decimal("1.25"),
                              currency="GBP", title="UK market price") for c in cards]

        class Cardmarket(PriceGuide):
            id, name = "cardmarket", "Cardmarket"

            def search_set(self, cards, ctx):
                return [Offer(marketplace="", card_id=c.card_id, url="cm", price=Decimal("2.00"),
                              currency="GBP", title="trend") for c in cards[:1]]

        with tempfile.TemporaryDirectory() as d:
            cards, prices = os.path.join(d, "binder_cards.csv"), os.path.join(d, "binder_prices.csv")
            with open(cards, "w", encoding="utf-8-sig", newline="") as f:
                f.write("Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID,English Name\n"
                        "MEGA Dream ex,M2a,Japanese,001,フシギダネ,M2a-001,Bulbasaur\n"
                        "MEGA Dream ex,M2a,Japanese,250,x,M2a-250,\n")
            _, out = self.run_main(plugins={"pulseapi": Pulse(), "cardmarket": Cardmarket()},
                                   binder=(cards, prices))
            with open(prices, encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(sorted((r["TCGdex Card ID"], r["Marketplace"], r["Price (GBP)"]) for r in rows),
                         [("M2a-001", "cardmarket", "2.00"), ("M2a-001", "pulseapi", "1.25"),
                          ("M2a-250", "pulseapi", "1.25")])
        self.assertIn("Pricing the binder page's 2 card(s) with Cardmarket and PulseAPI", out)

    def test_no_spares_priced_without_pulseapi(self):
        with tempfile.TemporaryDirectory() as d:
            spares, spare_prices = os.path.join(d, "spares.csv"), os.path.join(d, "sp.csv")
            with open(spares, "w", encoding="utf-8") as f:
                f.write("Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID\n"
                        "MEGA Dream ex,M2a,Japanese,001,x,M2a-001\n")
            _, out = self.run_main("--spares", spares, "--spare-prices-out", spare_prices)
            self.assertFalse(os.path.exists(spare_prices))
        self.assertNotIn("spare", out)

    def test_one_marketplace_only(self):
        rows, out = self.run_main("--marketplace", "euroshop")
        self.assertEqual({r["Marketplace"] for r in rows}, {"euroshop"})
        self.assertIn("Not found for sale: #003", out)


class EnvFileTests(unittest.TestCase):
    def env_file(self, text):
        path = tempfile.NamedTemporaryFile(suffix=".env", delete=False).name
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def test_reads_keys_values_quotes_and_export(self):
        env = {}
        loaded = price_search.load_env_file(self.env_file(
            "# PulseAPI\n\nPULSEAPI_KEY=pk_live_abc\nexport A = 'one two'\nB=\"x=y\"\nnot a line\n"), env)
        self.assertEqual(env, {"PULSEAPI_KEY": "pk_live_abc", "A": "one two", "B": "x=y"})
        self.assertEqual(loaded, ["PULSEAPI_KEY", "A", "B"])

    def test_environment_wins_and_missing_file_is_fine(self):
        env = {"PULSEAPI_KEY": "from-shell"}
        price_search.load_env_file(self.env_file("PULSEAPI_KEY=from-file\n"), env)
        self.assertEqual(env, {"PULSEAPI_KEY": "from-shell"})
        self.assertEqual(price_search.load_env_file("/no/such/.env", env), [])

    def test_main_uses_a_key_from_the_env_file(self):
        rows, out = MainTests.run_main(MainTests(), "--marketplace", "keyed",
                                       env_file=self.env_file("KEYED_SHOP_TOKEN=secret\n"))
        self.assertNotIn("Skipped", out)


class HtmlTableTests(unittest.TestCase):
    """The HTML price table: a row per missing card, a column per marketplace."""

    class Cells(html.parser.HTMLParser):
        """{card number: [(cell classes, link, text), ...]} from the table body,
        the card column's text by number, and the totals row's shop cells."""

        def __init__(self):
            super().__init__()
            self.rows, self.row, self.cell, self.headers, self.in_head = {}, None, None, [], False
            self.names, self.foot, self.in_foot = {}, None, False

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "thead":
                self.in_head = True
            elif tag == "tfoot":
                self.in_foot = True
            elif tag == "tr" and not self.in_head and "set" not in a.get("class", ""):
                self.row = []
            elif tag == "td" and self.row is not None:
                self.cell = [a.get("class", ""), None, ""]
            elif tag == "a" and self.cell is not None:
                self.cell[1] = a["href"]

        def handle_endtag(self, tag):
            if tag == "thead":
                self.in_head = False
            elif tag == "td" and self.cell is not None:
                self.row.append(tuple(self.cell))
                self.cell = None
            elif tag == "tr" and self.row and self.in_foot:
                self.foot = self.row
                self.row = None
            elif tag == "tr" and self.row:
                self.rows[self.row[0][2]] = self.row[2:]
                self.names[self.row[0][2]] = self.row[1][2]
                self.row = None

        def handle_data(self, data):
            if self.in_head and data.strip():
                self.headers.append(data)
            elif self.cell is not None:
                self.cell[2] += data

    def table(self, plugins, missing=MISSING, ordered=os.devnull):
        html_out = tempfile.NamedTemporaryFile(suffix=".html", delete=False).name
        MainTests.run_main(MainTests(), plugins=plugins, html_out=html_out, missing=missing,
                           ordered=ordered)
        parser = self.Cells()
        with open(html_out, encoding="utf-8") as f:
            self.html = f.read()
        parser.feed(self.html)
        return parser

    def test_one_row_per_card_and_cheapest_highlighted_and_linked(self):
        t = self.table({"jpshop": JapanShop(), "euroshop": EuroShop()})
        self.assertEqual(t.headers, ["#", "Card", "Euro Shop", "Japan Shop"])
        self.assertEqual(list(t.rows), ["#002", "#003", "#001"])
        (eu_cls, eu_url, eu_text), (jp_cls, _, jp_text) = t.rows["#002"]
        self.assertEqual((eu_cls, eu_url, eu_text), ("price best", "https://shop.example/M2a-002",
                                                     "£1.28"))
        # Japan Shop's cheapest copy of two, with its condition and the other copy counted.
        self.assertEqual((jp_cls, jp_text), ("price worn", "£1.50LP · +1"))
        # Its cheapest copy is only LP, so it's flagged; near mint ones aren't.
        self.assertEqual(self.html.count('<span class="worn">LP</span>'), 1)
        self.assertNotIn('<span class="worn">NM', self.html)
        # No Euro Shop copy of #003: an empty cell.
        self.assertEqual(t.rows["#003"][0], ("price", None, ""))

    def test_price_guide_gets_its_own_from_column_never_highlighted(self):
        t = self.table({"euroshop": EuroShop(), "guide": PriceGuide()})
        # Price guides come before the shops.
        self.assertEqual(t.headers, ["#", "Card", "Price Guide", "price guide", "Euro Shop"])
        # The guide's 0.04 is cheaper than Euro Shop's 0.17, but Euro Shop stays highlighted.
        self.assertEqual([c[0] for c in t.rows["#001"]], ["price guide", "price best"])
        self.assertEqual(t.rows["#001"][0][2], "from £0.04")

    def test_price_guide_can_name_its_own_prices(self):
        guide = PriceGuide()
        guide.guide_label, guide.guide_prefix = "market price", ""
        t = self.table({"euroshop": EuroShop(), "guide": guide})
        self.assertEqual(t.headers[2:4], ["Price Guide", "market price"])
        self.assertEqual(t.rows["#001"][0][2], "£0.04")
        self.assertEqual(t.foot[0][2], "£34.042 card(s)")

    def test_listings_above_a_market_price_are_marked_without_recolouring(self):
        guide = PriceGuide()
        guide.market_reference = True
        t = self.table({"euroshop": EuroShop(), "jpshop": JapanShop(), "guide": guide})
        # The market price column comes first, bold and sticky.
        self.assertEqual(t.headers[2:4], ["Price Guide", "price guide"])
        self.assertEqual(t.rows["#001"][0][0], "price guide stick edge market")
        # #001: Euro Shop's £0.17 is the cheapest listing but above the £0.04
        # market price, so it keeps its highlight and gains the marker.
        euro = t.rows["#001"][1]
        self.assertEqual(euro[0], "price best over")
        self.assertEqual(euro[2], "£0.17 ▲325%NM")
        # #003: Japan Shop's £45.00 is above the £34.00 market price.
        self.assertIn("over", t.rows["#003"][2][0])
        self.assertIn("▲32%", t.rows["#003"][2][2])
        # #002 has no market price, so nothing is marked.
        self.assertFalse(any("over" in c[0] or "under" in c[0] for c in t.rows["#002"]))

    def test_listings_below_a_market_price_are_marked_too(self):
        guide = PriceGuide()
        guide.market_reference = True
        # Japan Shop's cheapest #002 is ¥300 = £1.50; a 40 EUR (£34.00) market price is above it.
        guide.search = lambda card, ctx: offers_from({"M2a-002": [("40", "EUR", None)]}, card)
        t = self.table({"jpshop": JapanShop(), "guide": guide})
        cls, _, text = t.rows["#002"][1]
        self.assertIn("under", cls)
        self.assertNotIn("over", cls)
        self.assertEqual(text, "£1.50 ▼96%LP · +1")

    def test_no_marker_without_a_market_price_guide(self):
        t = self.table({"euroshop": EuroShop(), "guide": PriceGuide()})
        self.assertEqual(t.rows["#001"][1][0], "price best")

    def test_market_price_comes_first_then_other_price_guides_then_shops(self):
        market, other = PriceGuide(), PriceGuide()
        market.id, market.name, market.market_reference = "market", "Market", True
        t = self.table({"euroshop": EuroShop(), "guide": other, "market": market})
        self.assertEqual([h for h in t.headers if h != "price guide"],
                         ["#", "Card", "Market", "Price Guide", "Euro Shop"])

    def test_totals_row_sums_each_shops_cheapest_copies(self):
        t = self.table({"jpshop": JapanShop(), "euroshop": EuroShop(), "guide": PriceGuide()})
        # Euro Shop: 1.28 + 0.17; Japan Shop: 1.50 (cheapest of two) + 45.00; guide: 34.00 + 0.04.
        self.assertEqual([c[2] for c in t.foot], ["from £34.042 card(s)", "£1.452 card(s)",
                                                  "£46.502 card(s)"])

    def test_english_name_shown_above_the_printed_name(self):
        missing = json.loads(json.dumps(MISSING))
        missing["sets"][0]["missing"][0]["name_en"] = "Ivysaur"
        missing["sets"][1]["missing"][0]["name_en"] = "Bulbasaur"
        t = self.table({"euroshop": EuroShop()}, missing=missing)
        self.assertEqual(t.names, {"#002": "Ivysaurフシギソウ", "#003": "メガフシギバナex",
                                   "#001": "Bulbasaur"})

    def test_sets_in_set_number_order_each_sortable_by_missing_and_cost(self):
        missing = json.loads(json.dumps(MISSING))
        missing["sets"].reverse()
        t = self.table({"jpshop": JapanShop(), "euroshop": EuroShop()}, missing=missing)
        self.assertEqual(list(t.rows), ["#002", "#003", "#001"])
        self.assertIn('<tbody data-set="0" data-missing="2" data-unsold="0" data-cost="46.28">',
                      self.html)
        self.assertIn('<tbody data-set="1" data-missing="1" data-unsold="0" data-cost="0.17">',
                      self.html)
        self.assertIn('<select id="sort">', self.html)

    def test_cards_already_ordered_are_shaded_and_tagged(self):
        with tempfile.TemporaryDirectory() as d:
            ordered = os.path.join(d, "ordered.txt")
            with open(ordered, "w", encoding="utf-8") as f:
                f.write("# Cardmarket order\nM2a-003\nME01-001\n1 Some wants list line\n")
            t = self.table({"euroshop": EuroShop()}, ordered=ordered)
        self.assertEqual(t.names["#003"], "メガフシギバナexordered")
        self.assertEqual(t.names["#001"], "Bulbasaurordered")
        self.assertEqual(t.names["#002"], "フシギソウ")
        self.assertIn('<tr class="unsold ordered">', self.html)
        self.assertIn('<tr class="sold ordered">', self.html)
        self.assertIn("2 card(s) already ordered", self.html)

    def test_shop_a_card_was_ordered_from_is_ringed(self):
        with tempfile.TemporaryDirectory() as d:
            ordered = os.path.join(d, "ordered.txt")
            with open(ordered, "w", encoding="utf-8") as f:
                f.write("M2a-002 | 2026-10-01 | Japan Shop | 1 | Ivysaur\n"
                        "M2a-003 | 2026-10-01 | euro | 2 | Mega Venusaur ex\n")
            t = self.table({"jpshop": JapanShop(), "euroshop": EuroShop()}, ordered=ordered)
        (eu_cls, _, _), (jp_cls, _, _) = t.rows["#002"]
        self.assertEqual((eu_cls, jp_cls), ("price best", "price ordered-from worn"))
        # Euro Shop has no copy of #003 left, so its empty cell just says "ordered".
        self.assertEqual(t.rows["#003"][0], ("price ordered-from", None, "ordered"))
        self.assertEqual(t.rows["#003"][1][0], "price best")
        self.assertIn('title="Ordered from Japan Shop"', self.html)

    def test_no_ordered_file_tags_nothing(self):
        t = self.table({"euroshop": EuroShop()}, ordered=os.path.join(tempfile.gettempdir(), "none.txt"))
        self.assertNotIn("ordered", "".join(t.names.values()))
        self.assertNotIn("already ordered are shaded", self.html)


class HtmlOnlyTests(unittest.TestCase):
    PLUGINS = {"jpshop": JapanShop(), "euroshop": EuroShop(), "guide": PriceGuide()}

    @staticmethod
    def page(path):
        with open(path, encoding="utf-8") as f:
            return "".join(line for line in f if not line.startswith('<p class="sub">'))

    def test_redraws_the_same_table_from_the_csvs_without_searching(self):
        with tempfile.TemporaryDirectory() as d:
            out, guide = os.path.join(d, "offers.csv"), os.path.join(d, "guide.csv")
            first, second = os.path.join(d, "1.html"), os.path.join(d, "2.html")
            MainTests.run_main(MainTests(), "--out", out, plugins=self.PLUGINS, guide_csv=guide,
                               html_out=first)
            with patch.object(price_search, "search_all", side_effect=AssertionError("searched")), \
                    patch.object(price_search, "fetch_rate", side_effect=AssertionError("fetched")):
                MainTests.run_main(MainTests(), "--out", out, "--html-only", plugins=self.PLUGINS,
                                   guide_csv=guide, html_out=second)
            self.assertEqual(self.page(second), self.page(first))

    def test_cards_dropped_from_the_missing_list_drop_out(self):
        with tempfile.TemporaryDirectory() as d:
            out, guide = os.path.join(d, "offers.csv"), os.path.join(d, "guide.csv")
            html_out = os.path.join(d, "t.html")
            MainTests.run_main(MainTests(), "--out", out, plugins=self.PLUGINS, guide_csv=guide)
            missing = json.loads(json.dumps(MISSING))
            del missing["sets"][0]["missing"][1]  # #003 arrived
            MainTests.run_main(MainTests(), "--out", out, "--html-only", plugins=self.PLUGINS,
                               guide_csv=guide, html_out=html_out, missing=missing)
            page = self.page(html_out)
        self.assertIn("#002", page)
        self.assertNotIn("#003", page)

    def test_no_csvs_is_a_clear_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                MainTests.run_main(MainTests(), "--out", os.path.join(d, "none.csv"), "--html-only",
                                   guide_csv=os.path.join(d, "none2.csv"))
        self.assertIn("Run a search first", str(e.exception))

class SearchContextTests(unittest.TestCase):
    class FakeResponse(io.BytesIO):
        status = 200

        def __init__(self, body, headers=None):
            super().__init__(body)
            self.headers = Message()
            self.headers["Content-Type"] = "application/json; charset=utf-8"
            for k, v in (headers or {}).items():
                self.headers[k] = v

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    @staticmethod
    def http_error(req, code, headers=None):
        h = Message()
        for k, v in (headers or {}).items():
            h[k] = v
        return urllib.error.HTTPError(req.full_url, code, "", h, io.BytesIO())

    def cached_ctx(self, plugin=None, **kw):
        """A context with an empty cache, a clock that doesn't move and
        sleeps recorded in self.sleeps."""
        self.sleeps = []
        return SearchContext(plugin or EuroShop(), cache_dir=tempfile.mkdtemp(),
                             sleep=self.sleeps.append, clock=lambda: 0.0,
                             progress_stream=io.StringIO(), **kw)

    @staticmethod
    def age(ctx, url, seconds):
        path = ctx._cache_path(url, {})
        t = os.path.getmtime(path) - seconds
        os.utime(path, (t, t))
        return path

    def test_an_expired_page_is_checked_with_its_etag_and_reused_when_unchanged(self):
        ctx = self.cached_ctx(cache_ttl=3600)
        sent = []

        def urlopen(req, timeout):
            sent.append((req.get_header("If-none-match"), req.get_header("If-modified-since")))
            if len(sent) == 1:
                return self.FakeResponse(b'{"n": 1}', {"ETag": 'W/"abc"',
                                                       "Last-Modified": "Wed, 30 Sep 2026 07:55:21 GMT"})
            raise self.http_error(req, 304)

        with patch("urllib.request.urlopen", urlopen):
            ctx.fetch("https://a.example/1", as_json=True)
            path = self.age(ctx, "https://a.example/1", 7200)
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"n": 1})
            ctx.fetch("https://a.example/1", as_json=True)  # fresh again after the 304
        self.assertEqual(sent, [(None, None), ('W/"abc"', "Wed, 30 Sep 2026 07:55:21 GMT")])
        self.assertLess(time.time() - os.path.getmtime(path), 60)
        self.assertEqual((ctx.fetched, ctx.unchanged, ctx.cache_hits), (1, 1, 1))
        self.assertEqual(ctx.pages_summary(),
                         "1 page(s) fetched, 1 unchanged since last run, 1 from cache")

    def test_an_expired_page_that_changed_is_replaced(self):
        ctx = self.cached_ctx(cache_ttl=0)
        bodies = [(b'{"n": 1}', {"ETag": '"v1"'}), (b'{"n": 2}', {"ETag": '"v2"'})]
        sent = []

        def urlopen(req, timeout):
            sent.append(req.get_header("If-none-match"))
            if bodies:
                return self.FakeResponse(*bodies.pop(0))
            raise self.http_error(req, 304)

        with patch("urllib.request.urlopen", urlopen):
            ctx.fetch("https://a.example/1", as_json=True)
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"n": 2})
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"n": 2})
        self.assertEqual(sent, [None, '"v1"', '"v2"'])

    def test_a_page_without_validators_is_downloaded_again_once_expired(self):
        ctx = self.cached_ctx(cache_ttl=0)
        sent = []

        def urlopen(req, timeout):
            sent.append(req.header_items())
            return self.FakeResponse(b"{}")

        with patch("urllib.request.urlopen", urlopen):
            ctx.fetch("https://a.example/1")
            ctx.fetch("https://a.example/1")
        self.assertEqual(sent[0], sent[1])
        self.assertEqual(ctx.fetched, 2)

    def test_max_age_keeps_a_page_longer_than_the_cache_ttl(self):
        ctx = self.cached_ctx(cache_ttl=3600)
        calls = []

        def urlopen(req, timeout):
            calls.append(req.full_url)
            return self.FakeResponse(b"{}")

        with patch("urllib.request.urlopen", urlopen):
            ctx.fetch("https://a.example/1", max_age=86400)
            self.age(ctx, "https://a.example/1", 7200)
            ctx.fetch("https://a.example/1", max_age=86400)
        self.assertEqual(len(calls), 1)

    def test_post_json_sends_json_and_is_never_cached(self):
        ctx = self.cached_ctx(cache_ttl=3600)
        sent = []

        def urlopen(req, timeout):
            sent.append((req.get_method(), req.get_header("Content-type"), json.loads(req.data)))
            if len(sent) == 1:
                raise self.http_error(req, 429, {"Retry-After": "5"})
            return self.FakeResponse(b'{"ok": true}')

        with patch("urllib.request.urlopen", urlopen):
            self.assertEqual(ctx.post_json("https://a.example/api", {"q": 1}), {"ok": True})
            ctx.post_json("https://a.example/api", {"q": 1})
        self.assertEqual(sent, [("POST", "application/json", {"q": 1})] * 3)
        self.assertEqual(self.sleeps[:1], [5.0])  # the 429 is waited out
        self.assertEqual((ctx.fetched, ctx.cache_hits), (2, 0))
        self.assertEqual(os.listdir(ctx.cache_dir), [])

    def test_gzipped_responses_are_unpacked(self):
        ctx = self.cached_ctx()
        with patch("urllib.request.urlopen", lambda req, timeout: self.FakeResponse(
                gzip.compress('{"name": "ピカチュウ"}'.encode()), {"Content-Encoding": "gzip"})):
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"name": "ピカチュウ"})

    def test_a_429_is_waited_out_and_slows_the_plugin_down(self):
        plugin = EuroShop()
        plugin.min_interval = 1.0
        ctx = self.cached_ctx(plugin)
        answers = [{"Retry-After": "40"}, {}, None]

        def urlopen(req, timeout):
            a = answers.pop(0)
            if a is None:
                return self.FakeResponse(b"{}")
            raise self.http_error(req, 429, a)

        with patch("urllib.request.urlopen", urlopen):
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {})
        waits = [s for s in self.sleeps if s >= 30]
        self.assertEqual(waits, [40.0, 60.0])  # as asked, then the default backoff
        self.assertEqual(ctx._min_interval, 4.0)

    def test_a_429_asking_for_a_long_wait_is_raised(self):
        ctx = self.cached_ctx()

        def urlopen(req, timeout):
            raise self.http_error(req, 429, {"Retry-After": "3600"})

        with patch("urllib.request.urlopen", urlopen), \
                self.assertRaises(urllib.error.HTTPError):
            ctx.fetch("https://a.example/1")
        self.assertEqual(self.sleeps, [])

    def test_a_plugin_that_handles_its_own_429s_gets_them_straight_away(self):
        plugin = EuroShop()
        plugin.retry_rate_limits = False
        ctx = self.cached_ctx(plugin)

        def urlopen(req, timeout):
            raise self.http_error(req, 429, {"Retry-After": "5"})

        with patch("urllib.request.urlopen", urlopen), \
                self.assertRaises(urllib.error.HTTPError):
            ctx.fetch("https://a.example/1")

    @staticmethod
    def dns_error(code=socket.EAI_AGAIN):
        return urllib.error.URLError(socket.gaierror(code, "name resolution"))

    def test_a_dns_outage_is_waited_out(self):
        ctx = self.cached_ctx()
        answers = [self.dns_error(), self.dns_error(), None, self.dns_error(), None]

        def urlopen(req, timeout):
            a = answers.pop(0)
            if a:
                raise a
            return self.FakeResponse(b"{}")

        with patch("urllib.request.urlopen", urlopen):
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {})
            ctx.post_json("https://a.example/2", {})
        # An answer ends the outage, so the next one starts the waits again.
        self.assertEqual([s for s in self.sleeps if s >= 10], [10, 30, 10])

    def test_a_long_dns_outage_is_only_waited_out_once(self):
        ctx = self.cached_ctx()

        def urlopen(req, timeout):
            raise self.dns_error()

        with patch("urllib.request.urlopen", urlopen):
            for n in range(3):
                with self.assertRaises(urllib.error.URLError):
                    ctx.fetch(f"https://a.example/{n}")
        self.assertEqual([s for s in self.sleeps if s >= 10], [10, 30, 60, 120])

    def test_a_site_that_doesnt_exist_isnt_retried(self):
        ctx = self.cached_ctx()

        def urlopen(req, timeout):
            raise self.dns_error(socket.EAI_NONAME)

        with patch("urllib.request.urlopen", urlopen), \
                self.assertRaises(urllib.error.URLError):
            ctx.fetch("https://a.example/1")
        self.assertEqual(self.sleeps, [])

    def test_an_old_copy_is_used_when_the_site_cant_be_reached(self):
        ctx = self.cached_ctx(cache_ttl=0)
        answers = [b'{"n": 1}', urllib.error.URLError("timed out"), urllib.error.URLError("timed out")]

        def urlopen(req, timeout):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return self.FakeResponse(a)

        with patch("urllib.request.urlopen", urlopen):
            ctx.fetch("https://a.example/1", as_json=True)
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"n": 1})
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"n": 1})
        self.assertEqual(ctx.stale, 2)
        self.assertEqual(len(ctx._progress_stream.getvalue().splitlines()), 1)  # said once

    def test_an_old_copy_isnt_used_for_a_429_when_the_plugin_waits_it_out(self):
        ctx = self.cached_ctx(cache_ttl=0)
        ctx._retry_rate_limits = False
        with patch("urllib.request.urlopen", lambda req, timeout: self.FakeResponse(b"{}")):
            ctx.fetch("https://a.example/1")

        def limited(req, timeout):
            raise self.http_error(req, 429)

        with patch("urllib.request.urlopen", limited):
            self.assertEqual(ctx.fetch("https://a.example/1"), "{}")
            with self.assertRaises(urllib.error.HTTPError):
                ctx.fetch("https://a.example/1", stale_on_429=False)

    def test_a_404_isnt_hidden_by_an_old_copy(self):
        ctx = self.cached_ctx(cache_ttl=0)
        answers = [b"{}", 404]

        def urlopen(req, timeout):
            a = answers.pop(0)
            if a == 404:
                raise self.http_error(req, 404)
            return self.FakeResponse(a)

        with patch("urllib.request.urlopen", urlopen):
            ctx.fetch("https://a.example/1")
            with self.assertRaises(urllib.error.HTTPError):
                ctx.fetch("https://a.example/1")

    def test_fetch_caches_on_disk_and_paces_requests(self):
        plugin = EuroShop()
        plugin.min_interval = 2.0
        sleeps, now = [], [100.0]
        ctx = SearchContext(plugin, cache_dir=tempfile.mkdtemp(), sleep=sleeps.append,
                            clock=lambda: now[0])
        calls = []

        def urlopen(req, timeout):
            calls.append(req.full_url)
            return self.FakeResponse(b'{"ok": true}')

        with patch("urllib.request.urlopen", urlopen):
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"ok": True})
            self.assertEqual(ctx.fetch("https://a.example/1", as_json=True), {"ok": True})
            now[0] += 0.5
            ctx.fetch("https://a.example/2")
        self.assertEqual(calls, ["https://a.example/1", "https://a.example/2"])
        self.assertEqual(sleeps, [1.5])
        self.assertEqual((ctx.fetched, ctx.cache_hits), (2, 1))

    def test_shops_in_a_rate_group_share_one_pace(self):
        """Two Shopify shops are paced together: the second one's request waits
        for the group's next slot even though it has never asked before."""
        class ShopA(EuroShop):
            id, rate_group, min_interval = "shopa", "shopify", 0
        class ShopB(EuroShop):
            id, rate_group, min_interval = "shopb", "shopify", 0
        sleeps, now, groups = [], [100.0], {}
        make = lambda p: SearchContext(p, sleep=sleeps.append, clock=lambda: now[0],  # noqa: E731
                                       rate_groups=groups)
        a, b, alone = make(ShopA()), make(ShopB()), SearchContext(EuroShop(), sleep=sleeps.append,
                                                                  clock=lambda: now[0],
                                                                  rate_groups=groups)
        with patch("urllib.request.urlopen", lambda req, timeout: self.FakeResponse(b"{}")):
            a.fetch("https://a.example/1")
            b.fetch("https://b.example/1")
            alone.fetch("https://c.example/1")  # not in the group: no wait
        self.assertEqual(sleeps, [1.0])
        self.assertEqual(list(groups), ["shopify"])

    def test_a_429_holds_back_the_whole_rate_group(self):
        class ShopA(EuroShop):
            id, rate_group, min_interval = "shopa", "shopify", 0
        class ShopB(EuroShop):
            id, rate_group, min_interval = "shopb", "shopify", 0
        sleeps, now, groups = [], [100.0], {}
        stream = io.StringIO()
        a = SearchContext(ShopA(), sleep=sleeps.append, clock=lambda: now[0], rate_groups=groups,
                          progress_stream=stream)
        b = SearchContext(ShopB(), sleep=sleeps.append, clock=lambda: now[0], rate_groups=groups)
        req = type("Req", (), {"full_url": "https://a.example/1"})()
        answers = [self.http_error(req, 429), self.FakeResponse(b"{}"), self.FakeResponse(b"{}")]

        def urlopen(req, timeout):
            r = answers.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        with patch("urllib.request.urlopen", urlopen):
            a.fetch("https://a.example/1")
            sleeps.clear()
            b.fetch("https://b.example/1")
        # Shop A's 429 waited 30s (no Retry-After) and its retry took the
        # slot at +30s; shop B, which never got a 429, still waits for the
        # group's next slot, 2s (the doubled interval) after that.
        self.assertEqual(sleeps, [32.0])
        self.assertEqual(groups["shopify"].interval, 2.0)
        self.assertIn("all shopify shops' requests 2s apart", stream.getvalue())

    def test_fetch_prints_a_progress_line_every_few_seconds(self):
        now, stream = [0.0], io.StringIO()
        ctx = SearchContext(EuroShop(), sleep=lambda s: None, clock=lambda: now[0],
                            progress_interval=5.0, progress_stream=stream)
        with patch("urllib.request.urlopen", lambda req, timeout: self.FakeResponse(b"{}")):
            for _ in range(12):
                now[0] += 1.0
                ctx.fetch("https://a.example/page")
        self.assertEqual(stream.getvalue().splitlines(), [
            "[euroshop] still working: 5 page(s) fetched so far...",
            "[euroshop] still working: 10 page(s) fetched so far...",
        ])


class DiscoverTests(unittest.TestCase):
    def test_discover_returns_plugins_by_id(self):
        plugins = marketplaces.discover()
        for pid, plugin in plugins.items():
            self.assertEqual(plugin.id, pid)
            self.assertIsInstance(plugin, Marketplace)


class PriceOwnedTests(unittest.TestCase):
    def test_every_print_including_cards_tcgdex_does_not_have(self):
        asked = {}

        class Guide(Marketplace):
            price_guide = True

            def __init__(self, pid):
                self.id = self.name = pid

            def search_set(self, cards, ctx):
                assert ctx.state["every_print"]
                asked.setdefault(self.id, []).extend(c.card_id for c in cards)
                return [Offer(self.id, c.card_id, "u", Decimal("1.50"), "GBP", title=c.local_id) for c in cards]

        ctxs = {}
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "distribution_cards.csv"), "w", encoding="utf-8") as f:
                f.write("Set Name,TCGdex Set,Language,Card Number,Card Name,TCGdex Card ID\n"
                        "Inferno X,M2,Japanese,001,Oddish,M2-001\n"
                        "Battle Region,,Japanese,25,Pikachu,\nBattle Region,,Japanese,26,Raichu,\n")
            args = argparse.Namespace(missing_json=os.path.join(d, "missing_cards.csv"), sets=[],
                                      guide_out=os.path.join(d, "price_guide.csv"), include_uncertain=False)
            make_ctx = lambda p: ctxs.setdefault(p.id, SearchContext(p, progress_stream=io.StringIO()))  # noqa: E731
            with redirect_stdout(io.StringIO()):
                rows = price_search.price_owned([Guide("pulseapi"), Guide("cardmarket")], make_ctx, "GBP", args)
            with open(os.path.join(d, "owned_prices.csv"), encoding="utf-8-sig", newline="") as f:
                got = [(r["TCGdex Set"], r["TCGdex Card ID"], r["Listing Title"], r["Marketplace"])
                       for r in csv.DictReader(f)]
        self.assertEqual(rows, 4)
        self.assertEqual(asked, {"pulseapi": ["M2-001", "?25", "?26"], "cardmarket": ["M2-001"]})
        self.assertEqual(got, [("M2", "M2-001", "001", "pulseapi"), ("M2", "M2-001", "001", "cardmarket"),
                               ("", "", "25", "pulseapi"), ("", "", "26", "pulseapi")])
        self.assertFalse(any("every_print" in c.state for c in ctxs.values()))


if __name__ == "__main__":
    unittest.main()
