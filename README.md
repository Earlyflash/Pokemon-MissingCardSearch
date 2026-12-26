# Pokemon-MissingCardSearch

Lists the Pokémon TCG cards you're **missing from each set you collect**, by
comparing your [RareCandy](https://rarecandy.com) portfolio against the full
card list for each set on [TCGdex](https://tcgdex.dev).

New Japanese sets usually reach TCGdex weeks after release, so until a set
is there its card list is read from [scrydex](https://scrydex.com) instead
(English card names, no rarities). TCGdex takes over by itself once it has
the set.

It builds on two existing tools rather than re-implementing them, both
vendored as git submodules under `vendor/`:

- [RareCandyExporter](https://github.com/Earlyflash/RareCandyExporter) does
  the RareCandy export, run unchanged.
- [pokemon-binder-cover-tool](https://github.com/Earlyflash/pokemon-binder-cover-tool)'s
  `binder_cover.py` provides the TCGdex set search, fetch helper and dataset
  list. It's imported, not copied.

## Setup

```bash
git clone --recurse-submodules https://github.com/Earlyflash/Pokemon-MissingCardSearch
cd Pokemon-MissingCardSearch

# Only needed for --profile (running the export for you):
cd vendor/RareCandyExporter && npm install && cd ../..
```

Already cloned without `--recurse-submodules`? Run `git submodule update --init`.

The Python side needs only the standard library (Python 3.9+). Pillow isn't
needed, even though the binder cover tool uses it for drawing.

### Your files (~/PokemonData)

Everything that's yours rather than the code's lives outside the repository,
in `~/PokemonData` (or the folder named by the `POKEMON_DATA_DIR` environment
variable), which is created on first use: the RareCandy export and login
session, `missing_cards.csv`, `ordered.txt`, `ordered_arrived.txt` and `emails_filed.txt`,
`spares.csv`, `distribution.csv`, `distribution_cards.csv`, `distribution_sets.json`, `set_rarities.json`, `offers.csv`, `price_guide.csv`, `spare_prices.csv`, `deals_alerted.txt`,
`.env` and the `.price_cache/` folder, plus three folders: `pages/` (the HTML
pages `missing_cards.html`, `price_table.html`, `binder.html`, `spares.html` and
`distribution.html`),
`cardmarket/` (the Cardmarket wants list) and `logs/` (`nightly_search.log`,
`nightly_orders.log` and `nightly_problems.txt`). Every
default path below is in that folder, and a file given on the command line
is read from or written to exactly where you say.

## Usage

Export and compare in one go:

```bash
python missing_cards.py --profile Earlyflash
```

Or use a CSV you already exported with RareCandyExporter:

```bash
python missing_cards.py --csv earlyflash.csv
python missing_cards.py --csv earlyflash.csv --set "MEGA Dream ex" --set "Abyss Eye"
```

Only sets you already own at least one card from are checked, and by default
only sets you're **at least 70% of the way through** are listed. The rest are
named in a one-line summary; change the cut-off with `--min-complete`.

It prints a per-set report and writes every missing card to
`missing_cards.csv`:

```
MEGA Dream ex [M2a, Japanese]: own <owned>/<total> (<pct>%), missing <n>
  #002      フシギソウ (Ivysaur)
  ...
```

| Column | Meaning |
|---|---|
| Set Name | The set's name as RareCandy shows it |
| TCGdex Set | The TCGdex set id it was matched to |
| Language | Print language (from the RareCandy export) |
| Card Number | TCGdex's card number within the set |
| Card Name | TCGdex's card name (in that language's dataset) |
| TCGdex Card ID | Stable id, handy for the next step (marketplace search) |
| English Name | The card's English name, also for Japanese/Chinese/Korean cards (blank if unknown) |

### MEGA Dream ex reverse holos

Most of MEGA Dream ex's (M2a) cards #001-193 come in three prints: normal,
an Energy reverse holo, and a second reverse holo with a Poké Ball, Love
Ball, Quick Ball, Dusk Ball, Friend Ball or Team Rocket pattern. Cardmarket
sells each reverse as its own product, in a separate "MEGA Dream ex:
Additionals" expansion.

This is for the wants list only. `missing_cards.csv`, the report, `--json`
and the store search go by card, as for every other set: a card counts as
owned whichever print you have.

When the RareCandy export says which finish each copy is (its
Material/Finish column, filled in by RareCandyExporter's `--m2a-variants`),
missing_cards.py also writes `missing_prints.csv` next to
`missing_cards.csv` (or where `--prints-out` says), which wants_list.py reads.
It has the same columns plus **Finish** (`Normal`, `Energy Reverse Holo`,
`Love Ball Reverse Holo`, ...), and every print of those cards counts
separately there: each one you don't own is its own row, so missing a
Psyduck's two reverses gives two rows, and a card you own only as a reverse
still has its normal print listed. Cards with only one print (the ex,
trainers and secret rares), and every other set, are listed by card as in
`missing_cards.csv`. Each print's Cardmarket product comes from TCGdex,
which also supplies the pattern names; that's one more TCGdex request per
card in the set. A copy with no finish in the export (if the export had to
scrape RareCandy's card pages and one couldn't be read) counts as the normal
print, and the output names those cards.

`--profile` always asks RareCandyExporter for the finishes. It reads the
whole portfolio, finishes included, from RareCandy's API, which needs no login
and takes under a minute. Only if the API fails does the exporter scrape the
portfolio page instead, and then it reads the finishes from each owned M2a
card's page, which takes a few minutes and needs you signed in to RareCandy,
since only the profile's owner can see them there. To keep a login ready for
that, sign in once with:

```bash
python missing_cards.py --profile Earlyflash --headful
```

That scrapes in a browser window you can log in to RareCandy in, and the
login is kept in `~/PokemonData/.rarecandy-session.json` for later runs,
overnight ones included. It lasts 7 days and each run renews it for another
7, so you only need to log in again after a week without a run, or when
RareCandy stops renewing it (perhaps 30 days after logging in, when its
refresh token is dated to run out). If the API fails and there's no working
login, the export runs without finishes and `missing_prints.csv` lists M2a
by card too.

TCGdex only has Japanese names for Japanese cards, so English names come
from Cardmarket, which lists every card in English: each card's Cardmarket
product id comes from TCGdex, and its name from Cardmarket's free daily
product list (about 14 MB, kept in `~/PokemonData/.price_cache/` with the
price search's downloads and only downloaded again when it has changed), plus
one TCGdex request per missing card. Names found are kept in `~/PokemonData/.english_names.json`,
so each card is only looked up once and later runs don't need TCGdex or
Cardmarket for it. Cards TCGdex hasn't linked to a Cardmarket product yet,
usually from very new sets, or that couldn't be fetched, are left blank and
tried again next run. `--no-english-names` skips all of this.

### The set overview (missing_cards.html)

Every run also writes `missing_cards.html` in a `pages/` folder next to `missing_cards.csv` (or
where `--html` says): open it in a browser for an overview of your sets.
There's a section per language, the one you own the most cards in first,
split by series (Mega Evolution, Scarlet & Violet, ...), newest first. Each
set has a tile showing how far through it you are, coloured by how complete
it is, and how many cards it's missing. Tiles are sorted closest to
finished first, or by fewest missing, set name or set number. Click a tile
to see that set's missing cards below its series, one set per language at a
time.

Missing cards listed in `ordered.txt` (any print of them; see
[Cards on order](#cards-on-order-orderedtxt)) are marked with an orange "Ordered" badge,
which names the shop each was ordered from when you hover over it. Each
tile has an orange "ordered" bubble next to its "missing" one, saying how
many of its missing cards are on order, and the header has a "cards
ordered" box whenever any are.

With card pictures on, each missing card's picture has a small
rarity badge in its bottom-left corner. English cards show the symbol
printed on them where there's a well-known one (● common, ◆ uncommon,
★ rare, ★★ double rare, ...), Japanese cards the letter code they print
(C, U, R, RR, AR, SR, SAR, UR, MUR, R/RGB, ...), and anything else a short
code (ACE, PR, CSR, ...). Each rarity has its own colour, climbing from
grey through silver and bronze to gold for SAR and a deeper gold for UR and
MUR, with a rainbow for M6a's RGB rares. Hover over a badge for the
rarity's full name. The spares page shows the same badge next to each
card's name and on its picture, and `spares.csv` has a Rarity column. The colours are in
`rarity.py`.

Rarities come from TCGdex, one request per card, for every set the page
shows (not just those over `--min-complete`) and every spare. They're kept
in `~/PokemonData/.rarities.json` so each card is only looked up once.
Cards TCGdex has no rarity for yet (many Japanese ones) have no badge and
are tried again next run. `--no-rarities` skips this.

Under each missing card is a short line of prices from the last
[price search](#pricing-the-missing-cards), handy for pricing a card
quickly at a card show: **Pulse** (PulseAPI's UK market price; greyed out with a * when PulseAPI
sent none this time and it's the last price it did send), **CM**
(Cardmarket's trend price, converted to pounds; its cheapest "from" price
when there's no trend) and **Low** (the cheapest ungraded listing any shop
had). Under the pictures they sit in three columns, with a "–" for a
price that wasn't found, so they line up from card to card. Each one links to where it came from, and hovering shows more (the
shop, its condition, how many listings there were). The header says when
the prices are from, and **Show prices** hides them. missing_cards.py uses
the `offers.csv` and `price_guide.csv` next to `missing_cards.csv`, and
price_search.py puts its fresh prices into the page after every search
(`--html-only` too), so the overnight run keeps them up to date. Only cards
in `missing_cards.csv`, i.e. sets at or over `--min-complete`, are searched,
so cards from sets under the cut-off have no prices.

Sets you've started but are under the `--min-complete` cut-off get tiles
too, but sets under 10% complete (`--html-min-complete`) are left out, as
is a series or language with none at 10% or more, and the totals at the
top count only the sets shown. The Mega Evolution promos are left out too
(`--html-hide`). Sets that couldn't be checked are listed at
the end.

### Spares

Cards you own more than one copy of are listed in `spares.csv` next to
`missing_cards.csv` (or where `--spares-out` says), from every set, whatever
its completion: one row per card with how many copies are spare, the
purchase price the export gives (the export doesn't say which currency
that's in) and whether the card is in the set's base, i.e. numbered within
its printed count (001-081 of Abyss Eye's 081) rather than numbered past it,
like its ARs and SARs. A graded copy can be the one you keep but is never counted as a
spare, and where the export says which finish each copy is (MEGA Dream ex,
see above), each finish is a card of its own, so a normal print and its
reverse holo aren't spares of each other.

price_search.py prices them with PulseAPI after each search, into
`spare_prices.csv`, reusing the sets it has just read for the missing cards,
so it costs no extra requests for sets that are missing a card. Only plain
prints are priced, since PulseAPI's price is the standard print's. The
spares have a page of their own, below; the overview's **spares** tile links
to it.

#### The spares page (spares.html)

For trading, `spares.html` (in `pages/` next to `spares.csv`, linked from the overview
and the homepage) lists every spare, bulk included, as one table: the card (with its
English name), set and number, copies spare, PulseAPI's price for one, that
times the copies, and what RareCandy says you paid. It's sorted most
valuable first; search by English or Japanese name, number or set, show
one language with the **EN**/**JP** buttons (press again for all), pick a
set, sort by price each, copies, set or name, and **Hide bulk** (base cards
worth £1 or less, or unpriced) to see just what's worth trading. **Copy
list** copies the cards shown as plain text, one per line ("Morpeko ex
(モルペコex) · Abyss Eye M5 #115 · Japanese · ×1 · ~£21.30 each"), to paste
into a message. The totals at the top are for every spare and for those
that aren't bulk.

**View** switches between that list (with **Thumbnails** to show or hide
the small pictures), **Pictures**, the same cards as a grid of large
pictures that search, the set filter, Sort, Hide bulk and Copy list all
still work on, and **By set**, a tile per set with spares that aren't bulk,
most valuable first, each opening that set's pictures with their Pulse
price each and for every copy. Sort orders the sets and their pictures
too. The page remembers the view you last used.

missing_cards.py writes it with whatever prices the last search found, and
price_search.py rewrites it once it has priced the spares, using the
default £1 for bulk. To rebuild it by hand (say with a different bulk
price): `python spares_page.py --min-price 2`.

Each missing card's picture is shown (click one for a larger version);
untick **Show card pictures** for a plain list, and the page remembers the
choice. Pictures are only loaded for the set that's open. They come from TCGdex for English cards and from
[scrydex](https://scrydex.com), where RareCandy's own pictures come from,
for Japanese cards, which TCGdex has no pictures of. Cards neither has a
picture of show an empty frame.

`--json FILE` writes the same data grouped by set, plus any sets it couldn't
match, for other tools to consume:

```json
{
  "min_complete": 70,
  "sets": [{
    "set_id": "M2a", "set_name": "MEGA Dream ex", "language": "Japanese",
    "tcgdex_lang": "ja", "total": 250, "owned": 200, "percent_complete": 80.0,
    "missing": [{
      "card_id": "M2a-002", "set_id": "M2a", "set_name": "MEGA Dream ex",
      "local_id": "002", "name": "フシギソウ", "name_en": "Ivysaur", "language": "Japanese",
      "tcgdex_lang": "ja", "rarity": null, "finish": null
    }]
  }],
  "below_threshold": [{"set_id": "M5", "set_name": "Abyss Eye", "language": "Japanese",
                       "total": 118, "owned": 40, "percent_complete": 33.9}],
  "unmatched": [{"set_name": "...", "language": "English", "reason": "no TCGdex set found"}]
}
```

`rarity` is TCGdex's name for the card's rarity (see
[The set overview](#the-set-overview-missing_cardshtml)), or `null` where it
has none or `--no-rarities` was given. `finish` is always `null` for now.

### Flags

| Flag | Meaning |
|---|---|
| `--csv FILE` | A CSV exported with RareCandyExporter. |
| `--profile NAME` | RareCandy profile name or URL; runs RareCandyExporter first. |
| `--export-csv FILE` | Where `--profile` saves the export (default `rarecandy_export.csv` in `~/PokemonData`). The RareCandy login is cached in `~/PokemonData/.rarecandy-session.json`. |
| `--headful` | With `--profile`, scrape in a browser window you can sign in to RareCandy in, so the export still has MEGA Dream ex finishes on a night RareCandy's API fails (see above). |
| `--set NAME` | Only check this RareCandy set (repeatable). Default: every set in the collection. |
| `--map "NAME=CODE"` | Match a RareCandy set name to a TCGdex set code for this run (repeatable). |
| `--set-map FILE` | Set name overrides file (default `set_map.json`). |
| `--min-complete PERCENT` | Only list sets you already own at least this much of (default `70`). `0` lists every set you own a card from. |
| `--out FILE` | Where to write the missing cards (default `missing_cards.csv` in `~/PokemonData`). |
| `--html FILE` | Where to write the set overview (default `missing_cards.html` in a `pages/` folder next to `--out`). |
| `--html-min-complete PERCENT` | Leave sets under this much complete off the set overview (default `10`). |
| `--html-hide [SET_ID ...]` | Leave these sets off the set overview however complete they are (default `M-P mep`, the Mega Evolution promos). With no ids, hides none. |
| `--spares-out FILE` | Where to write the cards you own more than once (default `spares.csv` next to `--out`); see [Spares](#spares). |
| `--spares-min-price AMOUNT` | On the spares page, spares in a set's main numbering (not past it) worth this or less each at Pulse prices, or unpriced, count as bulk (default `1`). |
| `--json FILE` | Also write the missing cards as JSON, grouped by set (see below). |
| `--no-english-names` | Don't look up English names for non-English cards. |
| `--no-rarities` | Don't look up missing cards' rarities for the set overview's rarity icons. |
| `--ordered FILE` | Cards on order (default `ordered.txt` in `~/PokemonData`, if it exists). Any now in the collection are moved out to `--arrived`; see [Cards on order](#cards-on-order-orderedtxt). |
| `--arrived FILE` | Where arrived cards go (default `ordered_arrived.txt` next to `--ordered`). |
| `--keep-ordered` | Leave `ordered.txt` alone this run. |

## Pricing the missing cards

`price_search.py` takes `missing_cards.csv` (by default the one in
`~/PokemonData`, or the `--json` file above) and
asks each marketplace plugin which of those cards are for sale, then lists
every offer found, cheapest first per card, in GBP:

```bash
python missing_cards.py --csv earlyflash.csv
python price_search.py                        # ~/PokemonData/missing_cards.csv
python price_search.py missing.json            # the --json file works too
python price_search.py missing.json --marketplace deckdhq --cheapest-only
python price_search.py --list-marketplaces
```

While it runs, each marketplace reports its progress on stderr: when it
starts, how many pages it has fetched every few seconds, each set as it's
searched, and when it's done (with how many marketplaces are still going).
The slowest shops read their whole catalogue, e.g. Japan2UK's ~88 pages take
about a minute and a half, and later runs within 6 hours use the cache.

Older cached pages aren't simply downloaded again: each one is checked with
the site using the ETag / Last-Modified it came with, and a page that hasn't
changed comes back as a short "304 Not Modified" and the cached copy is used
(every shop plugin's site and Cardmarket's price file answer these; TCGdex
doesn't, so its card lookups for Cardmarket are kept for 30 days instead, as
a card's Cardmarket product never changes). If a site answers "429 Too Many
Requests", the search waits as long as the site asks (30s, then 60s, then
90s when it doesn't say), retries, and spaces that marketplace's requests
further apart for the rest of the run. Shopify counts one connection's
requests across all its shops together, so the Shopify shops (all but
DeckdHQ, R Adams, Midnight Cards, Cardmarket and PulseAPI) share one pace
between them, one request a second in all, and a 429 to any of them holds
all of them back and slows them down together. If the DNS server stops
answering, each marketplace waits and tries again for up to about 4 minutes
(10s, 30s, 60s, then 120s). If a site can't be reached at all, an
older cached copy is used and the progress line says so.

When it's finished it prints a per-set summary (how many missing cards are for sale, and what
buying the cheapest of each would cost) and writes the offers to
`offers.csv`. Prices are the listed item price converted to one currency;
**shipping isn't counted**. Graded slabs are included and compete on price
like any other copy; they're labelled with their grading company and grade
(e.g. `PSA 9`) in the `Grade` column and in the printed summary.

Some marketplaces only publish a price guide (one price per card, such as
Cardmarket's "from" price, the cheapest copy in any language or condition,
or PulseAPI's market price) rather than listings. Those
prices are printed in their own section after the offers, are never ranked
against real listings or counted in the totals, and go to their own CSV,
`price_guide.csv` (same columns as `offers.csv`).

It also writes `price_table.html` (in `pages/` next to `offers.csv`), the easiest way to
read the results: open it in a browser for one row per missing card, grouped
by set, and one column per marketplace. Sets come in set number order (M1L, M1S, M2,
M2a...); a menu at the top re-sorts them by fewest cards missing or cheapest to
complete (sets with cards nobody has for sale go last). Cards listed in
`ordered.txt` (see [Cards on order](#cards-on-order-orderedtxt)) are shaded and tagged
"ordered", and can be hidden with a tick box, so they aren't bought twice. The
shop each was ordered from (the third field of its `ordered.txt` line) has its
cell ringed; "Deckd" is enough to find DeckdHQ. Cards are named in English where
missing_cards.py found an English name, with the printed name underneath, and
the marketplace names stay at the top of the screen as you scroll. Each cell is that marketplace's
cheapest copy (with its condition or grade, and how many more copies it has),
and the price links straight to the listing. The cheapest listing for each
card is highlighted. Price-guide marketplaces get their own columns and are
never highlighted: Cardmarket's as "from" prices, PulseAPI's as "market
price". When PulseAPI has a market price for a card, any listing priced above
it gets a red "▲N%" next to its price (how far over), and any priced below
it a green "▼N%" (how far under); hover it for the amounts. The cell itself
isn't recoloured, so the cheapest listing's highlight still shows. Cells are
kept compact: under the price is only the grade, condition and "+N" other
copies (hover for the full wording), and column headers wrap. A cell whose copy
is in worse than near mint condition (LP, MP, HP or damaged) is red with a red
badge, even when it's the cheapest, so it isn't bought by mistake.
The **Low** price on the overview and in the binder page's card window gets the same badge. PulseAPI's
market price is the first column after the card name, in bold, followed by
Cardmarket's, then the shops; the card number, name and market price stay in
view when you scroll sideways. The last row totals each
marketplace: the sum of its cheapest copy of every card it has, and how many
cards that covers. A checkbox hides the cards
nobody has for sale.

| Flag | Meaning |
|---|---|
| `--marketplace ID` | Only search this marketplace (repeatable). Default: every marketplace whose settings are present. |
| `--list-marketplaces` | List the installed marketplace plugins and whether they're ready. |
| `--set NAME` | Only search this set, by name or TCGdex set id (repeatable). |
| `--currency CODE` | Currency to compare in (default `GBP`), converted with the same free rate service RareCandyExporter uses. |
| `--out FILE` | Where to write the offers (default `offers.csv` in `~/PokemonData`). |
| `--guide-out FILE` | Where to write price-guide prices, e.g. Cardmarket's (default `price_guide.csv` in `~/PokemonData`). |
| `--spares FILE` | The spares missing_cards.py listed, priced with PulseAPI when it's one of the marketplaces searched (default `spares.csv` next to the missing cards file); see [Spares](#spares). |
| `--spare-prices-out FILE` | Where to write the spares' PulseAPI prices (default `spare_prices.csv` next to `--guide-out`). |
| `--html-out FILE` | Where to write the HTML price table (default `price_table.html` in a `pages/` folder next to `--out`). |
| `--html-only` | Don't search: redraw the HTML table from the last run's `--out` and `--guide-out` CSVs, e.g. after editing `ordered.txt` or re-running missing_cards.py (cards no longer missing drop out). |
| `--ordered FILE` | Cards already ordered, shaded and tagged in the HTML table (default `ordered.txt` in `~/PokemonData`, if it exists). |
| `--cheapest-only` | Write only the cheapest offer per card. |
| `--include-uncertain` | Also count offers a marketplace isn't sure are the right print. |
| `--cache-ttl HOURS` | Use cached responses younger than this without asking the site (default 6). Older ones are re-checked with the site and reused if unchanged; `0` checks every page. |
| `--no-cache` / `--cache-dir DIR` | Marketplace responses are cached in `~/PokemonData/.price_cache/`; `--no-cache` downloads everything and saves nothing. |
| `--env-file FILE` | File of `KEY=value` settings such as `PULSEAPI_KEY` (default `~/PokemonData/.env`). Variables already set in the environment win. |
| `-v` | Print every request made. |

### Price history

Each search overwrites the last one's prices, so `value_history.py` copies
them, and how many of each card you own, into `value_history.db` in
`~/PokemonData`. It's a SQLite database: one file, nothing to install or
run. `nightly_search.sh` does this after every search, which prices every
print of every card you own into `owned_prices.csv` for it. It keeps
PulseAPI's market price for each print, Cardmarket's trend and cheapest
prices (reverse holos too), and the night's euro rate; the tables are described at the top of the script.
RareCandy's purchase prices aren't kept, as they aren't what was paid.

A night is filed under the date its prices were written, and recording it
again replaces it, so it's safe to run by hand. The database isn't uploaded
with the pages. It can't be rebuilt from anything else, so back it up.

### Running it overnight

Shops start answering "429 Too Many Requests" when they're read often, so
the quickest daytime search is one that hardly asks them anything. Run the
search overnight on your machine to refresh the cache (and wake up to a fresh
`offers.csv` and `price_table.html`), then search during the day with
`--cache-ttl 24` so it reads last night's pages from disk:

```bash
python price_search.py --cache-ttl 24
```

`nightly_search.sh` runs the overnight search and appends its output to
`~/PokemonData/logs/nightly_search.log`. Schedule it for 3am every day with cron (`crontab -e`,
using the folder you cloned into):

```
0 3 * * * /path/to/Pokemon-MissingCardSearch/nightly_search.sh
```

Each night it first brings the code up to date with `update.sh`, a
fast-forward `git pull` plus `git submodule update`, then restarts itself
so the run uses the new code. That way, changes pushed to the repository reach the
machine without logging in to it. If the pull fails (no network, or local
changes in the checkout), the log says why and the run carries on with the
code already there. `nightly_orders.sh` does the same. Set
`NIGHTLY_NO_UPDATE=1` in the crontab to turn this off.

The machine has to be on at 3am; cron doesn't catch up on a missed run
(`anacron` or a systemd timer with `Persistent=true` does, if you need
that). If you use a virtualenv, change `python3` in the script to that
environment's Python.

On its own it searches the `missing_cards.csv` you last wrote. Set
`RARECANDY_PROFILE` and it re-exports that RareCandy profile and rewrites
`missing_cards.csv` first, so cards that have arrived drop out of
`ordered.txt` overnight too (this needs Node.js and RareCandyExporter's
`npm install`, as for `--profile`). Either way it then rewrites the Cardmarket wants
lists in `~/PokemonData/cardmarket/` (see
[Adding the missing cards to a Cardmarket wants list](#adding-the-missing-cards-to-a-cardmarket-wants-list)):
`cardmarket_wants.txt` with the cards the report lists, one
`cardmarket_wants_<set>.txt` per set (the same cards) and
`additionals_wants.txt` with just the MEGA Dream ex reverse holos. To also pick up new orders from your
email first (see [Filling it in from order emails](#filling-it-in-from-order-emails)),
run `nightly_orders.sh` before it:

```
RARECANDY_PROFILE=Earlyflash
0 3 * * * /path/to/Pokemon-MissingCardSearch/nightly_orders.sh; /path/to/Pokemon-MissingCardSearch/nightly_search.sh
```

If something goes wrong overnight, you get an email rather than a silent
failure. That covers a step that fails (the code update, the RareCandy
export, the order or arrived emails, the price search or the upload), any
marketplace that couldn't search some of the sets (named with how many), and
also a RareCandy login that has expired on a night the export had to scrape,
so it ran without the MEGA Dream ex finishes. Each problem is added to `nightly_problems.txt` in
`~/PokemonData/logs`. At the end of the run, `alert_email.sh` emails the list with
the end of the log and the command to sign in again, using Claude Code and
your Microsoft 365 email like the deals email. Once the email has gone, the
file is cleared. If it can't be sent, the problems are kept and go out after
the next run. It goes to `ALERT_EMAIL_TO`, or else `DEALS_EMAIL_TO`, or else
your own address.

On a headless Linux box without Puppeteer's own Chrome, install your
distribution's Chromium, run `npm install` with `PUPPETEER_SKIP_DOWNLOAD=1`, and
add `PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium` to the crontab. In a
container that blocks user namespaces (such as an unprivileged LXC),
Chromium can't start its sandbox; on Debian, also add
`CHROMIUM_FLAGS=--no-sandbox`.

`nightly_orders.sh` stops Claude after 20 minutes (set `ORDER_EMAIL_TIMEOUT`,
e.g. `45m`, to change that) so a stuck run can't hold up the search. Each
script trims its log before writing to it, keeping the last `LOG_LINES`
lines (5000 for the orders log, 20000 for the search log).

### Deals email

`deals.py` lists the missing cards whose cheapest ungraded listing in the
last price search is under their Cardmarket trend price or their PulseAPI
market price (the CM and Pulse prices on the set overview), leaving out
cards in `ordered.txt`:

```bash
python deals.py                  # print them
python deals.py --min-under 10   # only cards at least 10% under
```

`deals_email.sh` emails them to you, through Claude Code and your Microsoft
365 email like the order emails (Claude may only send email and look up your
address). Schedule it for 7am, after the overnight search:

```
0 7 * * * /path/to/Pokemon-MissingCardSearch/deals_email.sh
```

It only emails when there's a deal it hasn't emailed before: a card's new
cheapest listing, or the same listing cheaper. The email still lists every
current deal, new ones first and marked NEW, each linking to the listing,
with the Cardmarket and PulseAPI prices and how far under them it is.
Emailed deals are noted in `deals_alerted.txt` in `~/PokemonData`. Settings,
in the environment or `~/PokemonData/.env`: `DEALS_EMAIL_TO` (default: your
own address), `DEALS_MIN_UNDER` (a percentage; default 0, any amount under)
and `DEALS_EVERY_DAY=1` to email every morning there are any deals. What it
did goes to `logs/nightly_search.log`.

#### The binder page (binder.html)

To check a binder on the shelf against what you own, `binder.html` (written
with the other pages, for the sets at least 70% complete, or `--min-complete`)
lays each set out a card to a pocket in set order: owned cards in full,
missing ones as a faint picture in an empty sleeve, outlined and tagged if
they're on order (`ordered.txt`), and spares with how many copies you have.
Hover over a card for its name in Japanese and English; click it (or tab to it
and press Enter) for a window with its big picture, names, number, whether
it's owned (and how many copies), missing or on order (and from where), and
its prices with links: PulseAPI's and Cardmarket's trend, and for missing
cards the cheapest listing found. ← → step through the cards while it's open.

Pick a set from the line of tiles at the top, which scrolls sideways (its logo, English name and how much
of it you own). Its binder starts closed, the cover being the set's logo
over its next-to-last card (usually the special art rare); open it and it shows two pages at
a time, page 1 alone on the right as in a real binder (one page at a time
on a phone). The inside cover has the set's numbers: cards (and how many
are secret rares), owned, missing, on order, spare copies, pages, what the
owned cards are worth and roughly what the rest cost at PulseAPI's UK
market prices (cards on order left out). The gear under the binder opens the
settings: 4, 9 or 12 pockets a page, whether the secret rares (cards numbered past the set's printed count) are
in the binder, and **Prices** to label each card with its PulseAPI price;
type a number or name in **Go to #** to find a card's page. Turn pages with
the arrows, the ← → keys or a swipe. The choices are remembered, and the
set is in the address (`binder.html#M7-Japanese`).

A set whose export says which finish each copy is (MEGA Dream ex) has a
second binder, **with variants**, a pocket per print: the main numbering's
cards that aren't ex, each followed by its Energy and Ball reverse holos,
then the main numbering's ex cards from the top of a new page, then the
ARs and up in number order. Reverse holos aren't priced, as PulseAPI's
price is the normal print's, but each shows PulseAPI's own picture of that
print, with its Energy, ball or Team Rocket pattern. The overnight search
notes where those are in `reverse_pictures.json`, and the next
`missing_cards.py` run downloads any it hasn't got to `pages/card_pictures/`
(about 40 MB), so each is fetched once, however often the pages are built or
looked at. Delete one to have it fetched again.

The prices come from `price_search.py`: `missing_cards.py` lists every card
of the binder sets in `binder_cards.csv`, the overnight search prices them
with PulseAPI and Cardmarket's price guide into `binder_prices.csv` (PulseAPI
reuses the sets it reads for the missing cards; Cardmarket looks each card
up on TCGdex once a month), and puts them in the page.

#### The distribution page (distribution.html)

`distribution.html` (written by `missing_cards.py` with the other pages) is
a table of every set you own a card from, however few, with a column per
rarity saying how many you have and the total at the end. Sets are in
release order, newest first (**Order** flips it), in a table per language.
Japanese and English rarities are matched, so both have the same columns (`RARITY_COLUMNS`
in `rarity.py`): AR with IR, SR with the English UR, SAR with SIR, the
Japanese UR (gold) with HR, MUR with MHR, CHR with Trainer Gallery. Every copy counts;
turn **Count duplicates** off to count each card once, whatever its finish.
Sealed products aren't counted.

Rarities are the export's, in the letters the cards print; where it gives
none, TCGdex's is used, and cards with neither (such as the base cards of the
Japanese 30th Celebration and MEGA Dream ex) are counted as Common.  Release dates are TCGdex's. Japanese sets
it can't be asked about by name are listed in `JA_RELEASES` in
`missing_cards.py`; a set with no date known goes last.

Where a number is just one card, point at it (or tap it) to see the card;
clicking goes to it on PulseTCG, or a Cardmarket search if PulseAPI doesn't
have it. A **-** means the set has no cards of that rarity, and a blank that
you own none, or that it isn't known. `price_search.py` gets both by reading
each set from PulseAPI into `distribution_sets.json`, about once a month
(every 3 days for a set out in the last 60): some 200 requests the first
night. TCGdex's rarities (`set_rarities.json`, fetched weekly) are added to
PulseAPI's, as each leaves some out.

The numbers are also
in `distribution.csv`, and every card counted in `distribution_cards.csv`, and `python distribution_page.py` rebuilds the page
from it.

### Reading the pages online

`publish.sh` uploads `missing_cards.html`, `price_table.html`, `binder.html`, `spares.html` and `distribution.html` (from
`~/PokemonData/pages`) to
[Cloudflare Pages](https://pages.cloudflare.com) with a homepage linking
them (`homepage.py`: a tile per page with its headline numbers, such as the
cards missing and what they're worth at Pulse prices, and a fan of its most
valuable cards' pictures; for the binders, a fan of the newest sets' binders), so you can read them from anywhere without exposing your own machine.
Cloudflare hosts the copies; nothing connects back to you.

1. In the Cloudflare dashboard, create an API token (My Profile → API Tokens
   → Create Token → Custom) with **Account → Cloudflare Pages → Edit**, and
   note your account ID (on the Workers & Pages overview).
2. Add both to `~/PokemonData/.env` (see `.env.example`):
   `CLOUDFLARE_API_TOKEN=...` and `CLOUDFLARE_ACCOUNT_ID=...`. Set
   `CF_PAGES_PROJECT` to use a project name other than
   `pokemon-missing-cards`.
3. Run `./publish.sh`. The first run creates the Pages project; the pages
   are then at `https://<project>.pages.dev`.

It also uploads `site/ucp-agent.json`, the agent profile Shopify's catalog
search fetches before answering (the `japan2uk` plugin names
`https://pokepaul.pages.dev/ucp-agent.json`; set `UCP_AGENT_PROFILE` if your
project is called something else). If you put Cloudflare Access in front of
the site, leave `/ucp-agent.json` outside it, or the shops can't read it.

Once `CLOUDFLARE_API_TOKEN` is set, `nightly_search.sh` runs `publish.sh`
before each search (so the new missing cards and spares are online within
minutes, with the previous night's prices) and again after it. It uses Wrangler 3 through `npx` (Wrangler 4 needs
Node 22), so it needs Node.js and npm.

**The pages are public** to anyone who finds the URL. To keep them to
yourself, put [Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/applications/configure-apps/self-hosted-public-app/)
(free for up to 50 users) in front: in Zero Trust → Access → Applications,
add a self-hosted application for `<project>.pages.dev` and
`*.<project>.pages.dev` (the second covers each deployment's own preview
URL) with a policy allowing your email address. You then sign in with a
one-time code sent to that address.

### Marketplaces

| ID | Marketplace | How it matches |
|---|---|---|
| `deckdhq` | [DeckdHQ](https://www.deckdhq.com), UK, GBP | Reads every active Pokémon listing from the site's public API once per run (about 11 requests). Listings with a set name match on set, card number and language (`exact`). eBay imports have no set name, so they match on the set name appearing in the title plus the number (`likely`), as do listings with no language. Promo listings match across DeckdHQ's various promo set names only when the number carries the card's set prefix (`SWSH277`, `SVP 176`) or the set name names the same promo series (e.g. "Scarlet & Violet Black Star Promos" for SVP); numbers like `063/SV-P` are Japanese promos and never match English promo sets, and Celebrations Classic Collection cards match on name because sellers use the original print numbers. A set code in the set name (`s12a VSTAR Universe`) outweighs a contradicting language tag. Prices include DeckdHQ's buyer fee. |
| `cardcargo` | [CardCargo](https://cardcargo.com), UK, GBP. Japanese cards only. | Searches the shop's in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two requests a set; reading the whole collection's product JSON instead was held up 5-20 minutes a night by Shopify's 429s). The search also finds its English cards, so only sets ending `(JPN)` match. Titles all look like `(#173/165) Pikachu - Holo [SV2a: Pokemon Card 151 (JPN)]`, so a card matches (`exact`) on its number plus the set name, with or without the code prefix, or a code prefix equal to its TCGdex set id; promo numbers like `152/S-P` match on the promo code instead. Vintage listings numbered `NO. 008` carry a Pokédex number, not a card number, so they never match. Each copy in stock is its own offer with its own condition, linked straight to that copy. |
| `radams` | [Radam's Poké Stop](https://www.radamspokestop.co.uk), UK, GBP. English, Japanese, Korean and Chinese cards. | Reads the whole shop from its ordinary "shop all" pages once per run (about 10 requests for its ~2,000 products; the shop's robots.txt disallows Squarespace's JSON view, so the plugin doesn't use it). When no English cards are being searched it reads only the shop's Japanese, Korean or Chinese category pages instead (2 requests for Japanese cards). Each product carries language and set tags, so a card matches (`exact`) on language, the `#` number in the title, and its set: a set code in the title or set tag (`sv2a`, `cs4aC`) equal to its TCGdex set id, a promo code after the number (`001/SM-p`), or for English sets the set tag naming the set (`swsh-evolving-skies`). Titles are hand-written, so a listing whose URL gives a different number than its title, or an English listing whose title doesn't name the card, is only `uncertain`. Matched products in stock are opened one by one for their copies: each condition in stock is its own offer, with sale prices applied. Korean and most Chinese sets rarely match because TCGdex has few of their card lists. |
| `japan2uk` | [Japan2UK](https://www.japan2uk.com), UK, GBP. Japanese cards only. | Searches the shop's in-stock listings once per set for its set code (`m2a`), through Shopify's catalog search (`search_catalog` on `/api/ucp/mcp`, see `marketplaces/shopify_ucp.py`): about 300 results in 2 requests for MEGA Dream ex, so the nine sets take a few seconds. It used to read the whole Japanese singles collection's product JSON (88 requests for ~21,500 products, most of them sold out), which Shopify's 429s stretched to about 5 hours a night. The shop fetches the agent profile `publish.sh` puts on the Pages site before it answers (see "Reading the pages online"); set `UCP_AGENT_PROFILE` to use one somewhere else. Titles end in the set code and number, like `Pokemon Jolteon Reverse Holo Pokemon 151 sv2a 135/165 Japanese Single Card`, so a card matches (`exact`) on its number plus a set code equal to its TCGdex set id; promo numbers like `237/SV-P` match on the promo code instead, and a few XY-era codes are mapped to TCGdex's (`xy11 Bb` is XY11a, `XY1` Collection X is XY1a). Graded copies are labelled with their grade (`PSA 10`); vintage graded listings with no set code never match. Every print of a number (normal, reverse holo, Master Ball) is offered for that card, with the print in the title. |
| `cardmarket` | [Cardmarket](https://www.cardmarket.com), EU, EUR. **Price guide, not listings.** | Cardmarket's site blocks automated reads and its API takes no new users, so this reads the price guide Cardmarket publishes as a free daily download (one ~15 MB file per run). The price is its `low`: the cheapest copy currently listed, in any language or condition and from any seller country, so an English near-mint copy shipped to the UK may cost more. Cards are tied to Cardmarket products through TCGdex, whose card records carry the Cardmarket product id (one TCGdex request per missing card), and link to the card's Cardmarket page. TCGdex links the Japanese 30th Celebration (M6a) cards to Cardmarket's Simplified Chinese printing, so for Japanese cards the plugin also reads Cardmarket's product list (~14 MB, once per run) and swaps each of those products for the Japanese one in the same place; the wants list does the same. A new set TCGdex doesn't have yet is matched by each card's place in Cardmarket's list of the set, as the wants list does. |
| `pulseapi` | [PulseAPI](https://pulseapi.dev) (the pricing API behind [PulseTCG](https://pulsetcg.io)), GBP. **Market price, not listings.** Needs an API key. | Create a key on the PulseAPI dashboard and put it in `~/PokemonData/.env` (copy `.env.example` there as `.env` and fill it in: `PULSEAPI_KEY=pk_live_...`), or set `PULSEAPI_KEY` as an environment variable; without it the plugin is skipped. `.env` lives outside the repository, so the key never gets committed. The price is PulseAPI's UK market price for a near-mint, ungraded copy (graded and played copies are separate PulseAPI products and are left out), or its blended UK+US price when there's no UK one, and links to the card's PulseTCG page. PulseAPI has its own set codes, so each set is found by trying the TCGdex set id with PulseAPI's language suffix (`m2_jp` for Japanese Inferno X), the id itself and its pokemontcg.io spelling (`sv03.5` is `sv3pt5`), and if none is a set PulseAPI has in that language, by searching a few missing cards by name (English name first) and taking the set their numbers come from, as long as more than one card agrees or the set name is close; the whole set is then read and cards match on set and number. Which PulseAPI set each of your sets turned out to be (or that it has none) is remembered in `~/PokemonData/.price_cache/pulseapi/set_ids_v2.json`, so later runs go straight to reading the set, and anything fetched in the last 6 hours comes from the cache. A card with several finishes gets the standard print's price, or each finish's (`likely`) when there's no standard print. PulseAPI sometimes sends a card with no price at all (overnight on 15 November 2026 it blanked over half the missing cards for a day), so each product's last price is kept in `~/PokemonData/.price_cache/pulseapi/last_prices.json` and used for up to 30 days when it sends none, titled "last seen <date>". Each set's cards that came back without a price, or weren't on PulseAPI at all, are logged (to `nightly_search.log` in the overnight run) with PulseAPI's `synced_at` time, to help work out why. Requests aren't spaced out: when PulseAPI's per-minute limit is reached (20 a minute on the free tier) the plugin waits as long as PulseAPI asks and carries on, and a used-up daily or monthly quota stops it with a message. Sets are read 500 cards a request on a paid key and 100 on the free tier. PulseAPI's batch endpoint isn't used: it only takes PulseAPI's own card ids, 50 at a time, so reading whole sets needs fewer requests. Only English, Japanese and Chinese prints are looked up. |
| `thepokestore` | [The Poké Store](https://thepokestore.co.uk), UK, GBP. Japanese cards only. | Searches the shop's in-stock listings once per set by the shop's name for it (which matches the product's tag), through Shopify's catalog search like `japan2uk`: one request per set, a few seconds for all nine. Its collection list is read once a week. It used to read the whole Japanese singles collection's product JSON, which Shopify's 429s stretched to nearly an hour a night. Titles are just `001/062 Froslass ex` and the set is the product's tag ("Raging Surf"); the shop's per-set collections are titled with the set code ("Raging Surf (sv3a)"), so a card matches (`exact`) on its number plus the tag's code equal to its TCGdex set id, or the tag equal to its set name. Each print in stock (Non-Holo, Holo, Poké Ball Holo, ...) is its own offer, named in the offer's title. The shop doesn't give a condition. |
| `cosmiccollectables` | [Cosmic Collectables](https://cosmiccollectables.co.uk), UK, GBP. Japanese cards only. | Searches the shop's in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two requests a set; reading the whole collection's product JSON instead was held up 5-20 minutes a night by Shopify's 429s). Requests are 5 seconds apart because the site's Cloudflare front turns away quicker ones; the search also finds English cards and other games, which carry no Japanese set code and never match. Titles look like `SWORD AND SHIELD, Shiny Star V (s4a) - 216/190 : Cinderace (Shiny Vault)` or `Heat Wave Arena sv9a - 003/063 : ...`, so a card matches (`exact`) on its number plus the title's set code equal to its TCGdex set id; promo numbers like `069/SV-P` match on the promo code. Titles that only name the set (mostly PSA slabs, `Vmax Climax - 232/184`) borrow the code other titles give that set name. Korean copies in the collection never match. Graded slabs are labelled with their grade; other listings are near mint per their description. The shop's titles are hand-typed and a few carry the wrong number or name, so check the offer's title. |
| `totalcards` | [Total Cards](https://totalcards.net), UK, GBP. Japanese cards only. | Searches the shop's in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two to six requests a set; reading the whole Japanese singles collection's product JSON instead, about 35 requests for ~8,400 products, was stretched to 2-2.5 hours a night by Shopify's 429s). The search also finds English cards and other games, so only Japanese products count: a SKU with `JPN` or `JPSC` in it (`POKJPSC-22304`), `Japanese` or `JPN` in the title or description, or a Japanese Language option. Titles look like `Pokemon - Mega Evolution - Nihil Zero - Mega Starmie ex - 111/080` with the shop's own English set names ("Hot Air Arena", "Glory of the Rocket Gang"), which the plugin maps to TCGdex set ids; a card matches (`exact`) on that set plus its number, or on the promo code of numbers like `124/S-P`. Some listings offer several languages as options, so only Japanese copies count. Conditions on the Cardmarket scale are mapped (EX to LP, GD and LP to MP, PL to HP, PO to DMG); plain listings have no stated condition. Graded slabs are labelled from the title or options. |
| `japangametcg` | [Japan Game & TCG Market](https://japan-game-tcg-market.myshopify.com), **Osaka, Japan, GBP** (the shop's own prices for UK buyers; ships to the UK from Japan). Japanese cards only. | Reads everything the shop has in stock (under 500 products: singles, graded, promos, vintage, plus sealed and consoles that never match) once per run, 2 requests, through Shopify's catalog search, like `japan2uk`; its product JSON was refused with 429s every night. Titles look like `【NM】Mega Dragonite ex SAR 246/193 | Mega Dream ex M2a | Japanese`, so a card matches (`exact`) on its number plus the set code equal to its TCGdex set id; promo numbers like `001/SV-P` match on the promo code, and titles with no code (vintage VS/e-Series) match on a `|` part equal to the set name. Condition comes from the 【】 tag (`NM-` counts as LP); `【PSA 10】` copies are labelled graded. Listings with two card numbers, bulk lots and the few Chinese cards never match. |
| `tcghouse` | [TCG House](https://tcg-house.co.uk), UK, GBP. English and Japanese cards. | Searches the shop's in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two requests a set; reading the whole collection's product JSON instead was held up 5-20 minutes a night by Shopify's 429s). Titles name the set with the shop's own label, like `Tyrunt Common ME03: Perfect Order 044/088 NM` or `ME02: Phantasmal Flames #079/094 Ambipom`, and the label is the only sign of language: Japanese sets carry their Japanese code (`SV1V: Violet ex`), English ones the English series code, and codes clash (`SV10` is both Destined Rivals and the Japanese Glory of Team Rocket), so the plugin maps each label to a TCGdex language and set; a card matches (`exact`) on that plus its number. An unmapped `<code>: <name>` label still matches when the code is the card's set id and the name contains its set name. Listings with no set (`Dusknoir #037/131`) and reprint groupings (Deck Exclusives, Prize Pack, Miscellaneous) never match. Everything is sold as Near Mint. |
| `pokepops` | [Pokepops](https://pokepops.cards), UK, GBP. Japanese cards only. | Reads everything the shop has in stock (a few hundred products) once per run, 1 request, through Shopify's catalog search, like `japan2uk`. A card matches (`exact`) on the number in the title plus the product's tags: the set code (`M2A`) equal to its TCGdex set id, or the set's English name when no tag is a code; promo numbers like `216/SV-P` match on the promo code. Only products tagged `Pokemon - Japanese` are read. Each condition in stock is its own offer. |
| `pokepals` | [PokePals](https://pokepals.co.uk), UK, GBP. Japanese cards only (the shop's English singles are skipped). | One search a run (3 requests) through Shopify's catalog search, like `japan2uk`, for the tag its Japanese singles share. Titles look like `Mega Clefable ex - 112/080 [M3 - 112/080]`, and a card matches (`exact`) on that number plus the set code in the `Set: M3: Nihil Zero` tag, for products tagged `Pokemon Japan`. Vintage cards listed by Pokédex number never match. |
| `tynesidetcg` | [Tyneside TCG](https://www.tynesidetcg.co.uk), UK, GBP. Japanese cards only. | Searches the shop's in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two requests a set; reading the whole collection's product JSON instead was held up 5-20 minutes a night by Shopify's 429s). The search also finds its English singles, so only titles saying `Japanese` match. Titles look like `Snorunt 200/193 – Mega Dream (Japanese Single)` and the set code is one of the product's tags (`M2A`), so a card matches (`exact`) on its number plus that tag equal to its TCGdex set id; promo numbers like `018/M-P` match on the promo code instead. Pokédex-numbered promos (`No. 184`), DP-era cards and Classic Collection cards never match. Each product is one listing; condition is only given when the title says so (`(LP Condition)`). |
| `midnightcards` | [Midnight Cards](https://midnightcards.co.uk), UK, GBP. Japanese cards only. | The shop's pages sit behind a Cloudflare browser check, so this reads its public WooCommerce Store API instead, filtered to the "Pokémon Japanese" brand, once per run (about 5 requests for its ~420 products, mostly Mega Evolution and recent Scarlet & Violet sets). Titles carry the set code and number (`Bouffalant — MEGA Dream ex (M2a) 140/193`), so a card matches (`exact`) on its number plus that code equal to its TCGdex set id, or the product's set-name attribute naming its set. Each product is one print, named in the offer's title; a product offering several prints at different prices has each one read for its own price and stock. The shop doesn't give a condition. |
| `titancards` | [Titan Cards](https://titancards.co.uk), UK, GBP. Almost all English cards; a few Japanese. | Searches the shop's in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two requests a set; reading the whole collection's product JSON instead was held up 5-20 minutes a night by Shopify's 429s). Titles look like `Gwynn 119/084 Special Illustration Rare Pokemon Card (Mega Evolution Pitch Black)`; the bracketed set name, minus its series prefix, is mapped to a TCGdex set id, so a card matches (`exact`) on language, set and number. Black Star promos (`SWSH226`) match the promo set, and gallery numbers (`TG05/TG30`) the gallery's own set. The few Japanese cards are from the 25th Anniversary promo pack, which TCGdex doesn't list yet, so they can't match for now. Bundles and mystery boxes are skipped. Every card is sold as near mint. |
| `cardattic` | [The Card Attic](https://thecardatticshop.co.uk), UK, GBP. Japanese cards only. | Reads everything the shop has in stock (a few hundred products) once per run, 2 requests, through Shopify's catalog search, like `japan2uk`; its product JSON was refused with 429s most nights. Titles are hand-written like `Steelix - 033/054 - XY11-Bb: Fever-Burst Fighter` or `Hop's Zacian ex - Battle Partners - 069/100`, with the same English set names Total Cards uses, so a card matches (`exact`) on its number plus that set name, a set code equal to its TCGdex set id (`XY11-Bb` is XY11a), or its own set name. The condition comes from the product description ("The condition of this card is Near Mint."); a product without one has no stated condition. The search finds the shop's English cards too, so a card from a set with the same name in both languages (151, Black Bolt, White Flare, Pokemon GO, 30th Celebration) is `uncertain` unless its title gives the Japanese set code or says it's Japanese. Graded copies are labelled with their grade. |
| `aberdeen` | [Aberdeen Collectables](https://aberdeencollectables.co.uk), UK, GBP. Japanese, English, Korean and Chinese cards. | Reads everything the shop has in stock (under 200 products) once per run, 1 request, through Shopify's catalog search, like `japan2uk`; its product JSON was refused with 429s every night. Each listing's description gives the set with its code and the card number (`Set: MEGA Dream ex (M2a)`, `Card number: 044/193`) and its Language tag gives the print, so a card matches on language, number and set: the code, a promo number's code (`262/SV-P`), or the set name (Japanese sets' English names as for Total Cards, English sets' official codes like `PFL` and names from TCGdex). The shop copies listings from each other and doesn't always tidy up, so a match is `uncertain` when the title and description give different numbers or the code and name point at different sets, or when the title's card name doesn't agree with the card's English name (a few Japanese listings carry another card's name). Graded copies are labelled with their grade (`PSA 10`, `GetGraded 9.5`). Listings that give no language (mostly vintage and Sword & Shield English commons) never match. |
| `nmdcollectables` | [NMD Collectables](https://www.nmdcollectables.co.uk), UK, GBP. Japanese cards only. | The whole shop is Japanese cards, mostly Scarlet & Violet and Mega Evolution sets, commons up to special art rares. Searches its in-stock listings for each set's code and name through Shopify's catalog search, like `japan2uk` (two to four requests a set); reading its product JSON took up to 16 minutes a night with Shopify's 429s. Titles look like `Suicune - 026/080 - Rare - m2 - Inferno X` so a card matches (`exact`) on its number plus the set code in the title, or the set's English name mapped to a TCGdex set id when there's no code. Poké Ball and Master Ball reverse holos are separate products with the same number, so they show up as extra offers named in the title. Booster boxes and bundles never match. Each product is one listing; the shop gives no condition. |

### Adding a marketplace

Each marketplace is one file in `marketplaces/`. Subclass `Marketplace` from
`marketplaces/base.py`, implement `search()` (one card) or `search_set()`
(a whole set at once, for sites that are cheaper to read that way), and end
the module with `PLUGIN = YourMarketplace()`. It's picked up automatically.
Set `price_guide = True` on a site that only publishes a price per card
rather than listings, and its prices are reported separately.

```python
from decimal import Decimal
from marketplaces.base import Marketplace, Offer, MATCH_EXACT

class ExampleShop(Marketplace):
    id = "exampleshop"             # used with --marketplace
    name = "Example Shop"
    languages = {"en", "ja"}       # TCGdex language codes it sells; None = all
    needs = ("EXAMPLE_API_KEY",)   # environment variables it requires
    min_interval = 1.0             # seconds between its requests

    def search(self, card, ctx):
        data = ctx.fetch(f"https://api.example/search?set={card.set_id}&no={card.local_id}",
                         headers={"Authorization": ctx.config["EXAMPLE_API_KEY"]}, as_json=True)
        return [Offer(marketplace=self.id, card_id=card.card_id, url=hit["url"],
                      price=Decimal(hit["price"]), currency=hit["currency"],
                      title=hit["title"], condition="NM", match=MATCH_EXACT)
                for hit in data["results"]]

PLUGIN = ExampleShop()
```

A plugin only has to know its own site. The core handles the rest: it sends
each plugin only the cards in languages it sells, runs marketplaces in
parallel while spacing each one's own requests, caches responses, converts
currencies, and carries on if one marketplace fails. How a plugin reads its
site is up to it (an API, web pages, a browser, or a file exported by hand).
Each offer says how sure the match is: `exact` (matched on set and card
number), `likely`, or `uncertain` (might be a different print; left out of
the cheapest unless `--include-uncertain`).

## Adding the missing cards to a Cardmarket wants list

`wants_list.py` writes the missing cards as a list to paste into the
"Add Deck List" box on a Cardmarket wants list, so they all go into one
wants list in a single paste:

```bash
python wants_list.py                      # ~/PokemonData/cardmarket/cardmarket_wants.txt
python wants_list.py --additionals-only --out ~/PokemonData/cardmarket/additionals_wants.txt
python wants_list.py missing.json --max-price 20            # leave out cards over £20
python wants_list.py missing.json --set "Abyss Eye" --min-price 1 --out abyss_eye.txt
python wants_list.py --split-sets           # one list per set
```

Cardmarket's box takes one card per line as amount, name and attacks, then
the version and expansion, sorted alphabetically
(`1 Mega Absol ex Terminal Period Claw of Darkness (V.2) (Mega Evolution)`);
trainers and energy need only the name. Without the expansion Cardmarket adds
the card from any set, and without the version any print of it in the set. A card whose name or attacks
contain its expansion's name keeps Cardmarket's brackets
(`1 Mega Rayquaza ex [Roar of the Ruler | Storm Emeralda] (V.4) (Storm Emeralda)`),
as flattened it loses its version or expansion in the box. Each card is matched to its Cardmarket product through TCGdex, or
for a new set TCGdex doesn't have yet, by its place in the set (Cardmarket
lists a set's products in card order; the whole set comes from
`binder_cards.csv`, and is only used if the two line up by name), and
the line is built from Cardmarket's own product name, so it matches what
Cardmarket expects. It also writes a CSV next to the list with every missing
card, its price and whether it made the list, so you can check it against
Cardmarket's report of what it added.

| Flag | Meaning |
|---|---|
| `--out FILE` | Where to write the list (default `cardmarket_wants.txt` in `~/PokemonData/cardmarket`). |
| `--csv-out FILE` | The per-card CSV (default: `--out` with `.csv`). |
| `--split-sets` | Write each set's list to its own file instead of one list: `--out` with the set's name added (`cardmarket_wants_destined-rivals.txt`; the language too when a set is collected in more than one). The CSV stays one file. |
| `--set NAME` | Only include this set, by name or TCGdex set id (repeatable). |
| `--additionals-only` | Only list reverse holo prints (MEGA Dream ex: Additionals); see below. |
| `--exclude-additionals` | Leave out reverse holo prints (MEGA Dream ex: Additionals). |
| `--max-price AMOUNT` / `--min-price AMOUNT` | Leave out cards priced above / below this. |
| `--price FIELD` | Price-guide figure the filters use: `trend` (default, falls back to `low` when a card has none), `low`, `avg`, `avg7` or `avg30`. |
| `--ordered FILE` | Cards already ordered, left out of the list (default `ordered.txt` in `~/PokemonData`, if it exists; see below). |
| `--skip-unpriced` | Also leave out cards Cardmarket has no price for (kept by default). |
| `--currency CODE` | Currency for prices and filters (default `GBP`). |

Cards listed in `ordered.txt` are left out, so you don't double up on cards
you've already ordered (see [Cards on order](#cards-on-order-orderedtxt)). A
line copied straight from an earlier list
(`1 Mega Absol ex Terminal Period Claw of Darkness (V.2) (Mega Evolution)`)
works there as well as a card id.

Prices come from Cardmarket's public daily price guide (in EUR, converted).
Expansion names are read off Cardmarket's sealed products ("Abyss Eye
Booster" -> "Abyss Eye"); a set with none falls back to the set name in the
missing cards file. Versions number same-named cards within an expansion in
Cardmarket's product order (Mega Evolution's Mega Absol ex #086, #161 and #180
are V.1, V.2 and V.3). The box has no way to set language or minimum
condition, so set those on the wants list after pasting.

The lines use the names in Cardmarket's downloadable product list, but the
box matches the names on Cardmarket's site, and the two can differ: when
Delta Reign came out, the site renamed some Storm Emeralda cards' attacks to
their English names ("Quatro-Hold" became "Quadruple Hold"), and the
download kept the old ones. If a line comes back as not added, look up the
card on Cardmarket and add its current name to `RENAMED_CARDS` in
`wants_list.py`, under its `idMetacard` from the product list. The
versions can differ too: a version the site doesn't know is ignored and
the card's first print added instead (30th Celebration JP's Mew ex #135 is
V.2 on the site, not the V.3 its place in the product list gives). Add
those to `SITE_VERSIONS`, under the product's `idProduct`.

Missing MEGA Dream ex reverse holos (see [MEGA Dream ex reverse holos](#mega-dream-ex-reverse-holos))
each get their own line, from that print's own Cardmarket product in "MEGA
Dream ex: Additionals" (colon included): the Energy reverse is V.1 and the Ball (or Team
Rocket) one V.2, e.g.

```
1 Psyduck Damp Ram (V.1) (MEGA Dream ex: Additionals)
1 Psyduck Damp Ram (V.2) (MEGA Dream ex: Additionals)
```

Their prices are Cardmarket's reverse holo figures (`trend-holo` and so on).
These lines come from `missing_prints.csv`, which wants_list.py reads with
`--additionals-only`. Otherwise it reads `missing_cards.csv`, so the list
holds the same cards as the report, one line each, and no reverse holos.
For every print of every missing card in one list, reverses included, pass
`~/PokemonData/missing_prints.csv` as the file; add `--exclude-additionals`
to that to leave the reverses out but keep each normal print you're
missing, even of a card you have a reverse of.

## Cards on order (ordered.txt)

`ordered.txt` (in `~/PokemonData`) lists cards you've bought
that haven't reached your RareCandy collection yet, so price_search.py shades
them and wants_list.py leaves them out. One card per line:

```
# card id | date ordered | shop | order number | seller | the card as the order named it
me01-161 | 2026-09-28 | Cardmarket | 1234567890 | seller KardKafe | Mega Absol ex 161/132
M2a-003 | 2026-09-29 | Japan2UK | #40112 | Mega Venusaur ex 003/193 (M2a)
1 Mega Absol ex Terminal Period Claw of Darkness (V.2) (Mega Evolution)
```

Only the part before the first ` | ` is read: a TCGdex card id (as in the
missing cards CSV's TCGdex Card ID column) or a Cardmarket wants list line.
For one of a MEGA Dream ex card's reverse holos, follow the id with `energy`
or `ball` (`M2a-032 energy`); the id alone is the normal print. When the
order doesn't say which pattern (Cardmarket's emails often don't), use
`either` (`M2a-032 either`): both patterns count as on order, so neither is
bought again, and the line moves to `ordered_arrived.txt` once one of them
turns up in the collection (one line per pattern that turns up).
The rest is notes. A card id line is one copy; list it twice for two. Lines
starting with `#` are comments; put `# cancelled ` in front of a card's line
when its order is cancelled or refunded. For marketplace orders, a
`seller <name>` field after the order number names the seller (left out for
orders from a shop itself).

`python ordered.py sort ~/PokemonData/ordered.txt` sorts the file by order
date, then shop, then order number, so each order's cards sit together; cancelled
lines sort with their order and other comments stay at the top.

Each time missing_cards.py runs, any card id line whose card is now in the
collection is moved out of `ordered.txt` onto the end of
`ordered_arrived.txt`, tagged `| arrived <date>`, and listed in the output.
It's checked against every set it compared with the collection, including
ones under `--min-complete`; cards from sets you don't own any of yet stay
put until the first one arrives. Wants list name lines can't be tied to a
card, so they're left for you to remove and counted in the output. Pass
`--keep-ordered` to skip this.

### Checking a basket before you pay

The wants list is only rebuilt overnight, and nothing stops you adding a
card that isn't on it. So before paying on Cardmarket, copy the cards from
the basket (or an order's page) and paste them into:

```bash
python basket_check.py               # paste, then Ctrl-D on a line of its own
python basket_check.py basket.txt    # or from a file
```

It says which cards you already own, already have on order (and from whom),
have in the basket twice, or need. It reads lines such as `1x  N's Vanillish
(xm2a 038)`, where the `x` is Cardmarket's code for a set's "Additionals"
(reverse holos). For MEGA Dream ex it takes the pattern from the seller's
note below ("Energy", "Love ball", "dragon"). If the note doesn't say and you
only need one of the two, the card is listed under "Check before buying" with
the version to look for: V.1 is Energy and V.2 the ball.

It works offline from last night's `rarecandy_export.csv` and
`distribution_cards.csv` and the current `ordered.txt`, so it doesn't know
about cards scanned since, or bought since and not yet in `ordered.txt`.
Cards with a set code it doesn't know (most English sets, where Cardmarket's
codes aren't TCGdex's) are compared by name and number, and listed to check.

### Filling it in from order emails

Claude can read order confirmations from your email and add their cards to
`ordered.txt`. The prompt is in `order_emails_prompt.txt`.

- **On a machine that's always on:** `nightly_orders.sh` runs it with the
  Claude Code CLI (`claude -p`), which has to be logged in with your email
  connected (Microsoft 365 by default; set `ORDER_EMAIL_TOOLS` to the tool
  names of another email connector). Claude may only search and read email,
  read `~/PokemonData`, edit `ordered.txt` and fetch from TCGdex. Its report
  is appended to `~/PokemonData/logs/nightly_orders.log`, and `ordered.txt` is
  sorted afterwards. A card it adds in a language other than Japanese or
  English (a Korean copy bought by mistake, say) is noted in
  `nightly_problems.txt`, so the problem alert email tells you while the order
  can still be cancelled. Schedule it before
  `nightly_search.sh` (see [Running it overnight](#running-it-overnight)).
- **Or in Claude Cowork:** make a daily scheduled task, give it your
  `~/PokemonData` folder, and paste in the prompt from
  `order_emails_prompt.txt`.

Then run missing_cards.py as usual (for example `python missing_cards.py
--profile Earlyflash --json missing.json`) and cards that have arrived drop
out of `ordered.txt` by themselves. The order number in each line, kept in
`ordered_arrived.txt` after the card arrives, is what stops the email task
adding an order twice.

Emails don't always pin down the card. Cardmarket's give no card number, so
the two halves of a LEGEND card look the same. When the set is known and
only one of the cards that fit is in `missing_prints.csv`, Claude uses that
one and ends the line with "(id picked from missing list)" so you can check
it. A card it still can't place goes in by name: fix those lines by hand,
because only lines with a card id show as ordered on the pages, are left out
of the price search and move to `ordered_arrived.txt` by themselves.
`nightly_orders.sh` notes each new one in `nightly_problems.txt`, so the
problem alert email tells you, and `python ordered.py unnumbered
~/PokemonData/ordered.txt` lists them all.

### Filing the emails of orders that have arrived

Once every card of an order has arrived (no line of it is left in
`ordered.txt`, other than cancelled ones), `nightly_search.sh` has Claude
move that order's emails out of your Inbox into `Inbox/Orders/Pokemon`
(set `ARRIVED_EMAIL_FOLDER` to another path). That's its confirmation,
payment, dispatch and tracking emails, and the seller's messages about it.
An email that also covers an order still on its way, such as Cardmarket's
"Thank you for your purchase" for several shipments, stays put until
they've all arrived. The prompt is in `arrived_emails_prompt.txt` and
the script is `arrived_emails.sh`, which runs right after missing_cards.py.

Claude may only search, read and move email and read `~/PokemonData`. It
can't delete or reply. Each order Claude finishes is added to
`emails_filed.txt` in `~/PokemonData`, so it's filed only once; an order it
didn't get to is tried again the next night. When nothing new has arrived,
Claude isn't started. No more than `ARRIVED_EMAIL_MAX_ORDERS` (default 25)
orders go per night, so a backlog of older orders clears over a few
nights. `python ordered.py arrived-orders ~/PokemonData/ordered.txt` lists
what's waiting.

## How it works

1. Every card in the export is grouped by **set name + print language**, so
   an English and a Japanese collection of the same set are checked
   separately against the right card list.
2. Each set name is matched to a TCGdex set id: first via `set_map.json`,
   then an exact name match across TCGdex's Japanese, English, Chinese and
   Korean datasets, then the binder cover tool's code/name search. The
   datasets for the cards' own language are searched first, as one name can
   be a different set in each: English "30th Celebration" is TCGdex's `30th`,
   while Japanese TCGdex calls M6a "30th CELEBRATION".
3. The set's card list is fetched from the TCGdex dataset for that print
   language only (English for languages TCGdex's datasets here don't cover,
   such as German or French). Japanese, Chinese and Korean sets are numbered
   differently, so if TCGdex has no list in the right language the set is
   reported as unmatched rather than checked against the wrong list.
4. Card numbers are compared with leading zeros and `/total` suffixes
   ignored, so RareCandy's `76` matches TCGdex's `076`.

The export calls a card Japanese when it can't tell its language from its
picture, so a "Japanese" card from a set that only came out in English (its
name is one of TCGdex's English sets and not a Japanese one) is taken to be
English, on every page.

## When a set isn't found

RareCandy names Japan-exclusive sets in English (e.g. "MEGA Dream ex"), but
TCGdex only stores their Japanese name until they get an English release.
Those sets need an entry in `set_map.json`, keyed by the language RareCandy
reports:

```json
{
  "Japanese": { "MEGA Dream ex": "M2a" },
  "Any": { "Some Set": "sv01" }
}
```

The report lists any set it couldn't match. Find the right code with the
binder cover tool's `python vendor/pokemon-binder-cover-tool/binder_cover.py --list-sets`.

The report also flags cards you own whose number isn't in TCGdex's list,
which usually means the set was matched to the wrong TCGdex set.

## Limitations

- A card counts as owned if you own any copy of it. Print finishes are only
  checked separately for MEGA Dream ex's wants list, and only when the
  export includes them (see [MEGA Dream ex reverse holos](#mega-dream-ex-reverse-holos)):
  RareCandy doesn't record finishes for other sets.
- TCGdex can lag behind brand-new releases; a set it hasn't indexed yet
  will show as unmatched or incomplete.
- Completion counts distinct card numbers owned against TCGdex's total for
  the set, secret rares included.

## Tests

```bash
python -m unittest discover -s tests -v
```

TCGdex calls are mocked, so the suite runs offline.
