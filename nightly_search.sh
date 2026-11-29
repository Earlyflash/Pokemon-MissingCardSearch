#!/bin/sh
# Runs the price search overnight so the cache, offers.csv and
# price_table.html in ~/PokemonData (or $POKEMON_DATA_DIR) are fresh in the
# morning. Schedule it with cron (see "Running it overnight" in README.md).
# It first pulls the latest code (update.sh) and restarts itself to run it;
# set NIGHTLY_NO_UPDATE=1 to skip that.
# With RARECANDY_PROFILE set, it first re-exports that RareCandy profile and
# rewrites missing_cards.csv (moving arrived cards out of ordered.txt); if
# that fails, the search uses the missing_cards.csv already there.
# arrived_emails.sh then moves the emails of orders that have fully arrived
# into your orders mail folder.
# --cache-ttl 0 rechecks every page with the shops; unchanged pages cost a
# short "not modified" reply rather than a download. With
# CLOUDFLARE_API_TOKEN in the environment or the data folder's .env, the
# pages are then uploaded to Cloudflare Pages by publish.sh. The log keeps
# its last LOG_LINES (default 20000) lines.
DATA_DIR="${POKEMON_DATA_DIR:-$HOME/PokemonData}"
mkdir -p "$DATA_DIR" || exit 1
cd "$(dirname "$0")" || exit 1
LOG="$DATA_DIR/nightly_search.log"
if [ -f "$LOG" ]; then
    tail -n "${LOG_LINES:-20000}" "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi
[ -z "$NIGHTLY_UPDATED" ] && echo "=== $(date '+%Y-%m-%d %H:%M') nightly search" >> "$LOG"
if [ -z "$NIGHTLY_NO_UPDATE$NIGHTLY_UPDATED" ]; then
    # sh reads this file as it goes, so carry on in the updated copy, not this one.
    sh ./update.sh >> "$LOG" 2>&1
    NIGHTLY_UPDATED=1 exec sh "./$(basename "$0")" "$@"
fi
if [ -n "$RARECANDY_PROFILE" ]; then
    python3 missing_cards.py --profile "$RARECANDY_PROFILE" >> "$LOG" 2>&1
fi
./arrived_emails.sh >> "$LOG" 2>&1
python3 price_search.py --cache-ttl 0 >> "$LOG" 2>&1
if [ -n "$CLOUDFLARE_API_TOKEN" ] || grep -q '^CLOUDFLARE_API_TOKEN=' "$DATA_DIR/.env" 2>/dev/null; then
    ./publish.sh >> "$LOG" 2>&1
fi
