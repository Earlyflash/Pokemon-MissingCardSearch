#!/bin/sh
# Runs the price search overnight so the cache, offers.csv and
# price_table.html in ~/PokemonData (or $POKEMON_DATA_DIR) are fresh in the
# morning. Its log, nightly_search.log, is in the data folder's logs/. Schedule it with cron (see "Running it overnight" in README.md).
# It first pulls the latest code (update.sh) and restarts itself to run it;
# set NIGHTLY_NO_UPDATE=1 to skip that.
# With RARECANDY_PROFILE set, it first re-exports that RareCandy profile and
# rewrites missing_cards.csv (moving arrived cards out of ordered.txt); if
# that fails, the search uses the missing_cards.csv already there.
# wants_list.py then rewrites the Cardmarket wants lists in the data
# folder's cardmarket/ (the whole list, one per set and one of just the
# MEGA Dream ex reverse holos).
# arrived_emails.sh then moves the emails of orders that have fully arrived
# into your orders mail folder.
# --cache-ttl 0 rechecks every page with the shops; unchanged pages cost a
# short "not modified" reply rather than a download. With
# CLOUDFLARE_API_TOKEN in the environment or the data folder's .env, the
# pages are uploaded to Cloudflare Pages by publish.sh twice: before the
# search (fresh missing cards and spares, last night's prices) and after it.
# After the search, value_history.py saves the prices and what you own to
# value_history.db, to track the collection's value over time.
# The log keeps its last LOG_LINES (default 20000) lines. Anything that fails,
# including single shops' set searches, and a RareCandy login that needs
# redoing, is noted in nightly_problems.txt and
# emailed to you at the end by alert_email.sh.
DATA_DIR="${POKEMON_DATA_DIR:-$HOME/PokemonData}"
LOG_DIR="$DATA_DIR/logs"
mkdir -p "$LOG_DIR" || exit 1
cd "$(dirname "$0")" || exit 1
LOG="$LOG_DIR/nightly_search.log"
PROBLEMS="$LOG_DIR/nightly_problems.txt"
# Logs used to be at the top of the data folder: carry them over once.
for old in nightly_search.log nightly_problems.txt; do
    [ -f "$DATA_DIR/$old" ] && cat "$DATA_DIR/$old" >> "$LOG_DIR/$old" && rm -f "$DATA_DIR/$old"
done
problem() { echo "$(date '+%Y-%m-%d %H:%M') nightly_search: $*" >> "$PROBLEMS"; }
if [ -f "$LOG" ]; then
    tail -n "${LOG_LINES:-20000}" "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi
[ -z "$NIGHTLY_UPDATED" ] && echo "=== $(date '+%Y-%m-%d %H:%M') nightly search" >> "$LOG"
if [ -z "$NIGHTLY_NO_UPDATE$NIGHTLY_UPDATED" ]; then
    # sh reads this file as it goes, so carry on in the updated copy, not this one.
    sh ./update.sh >> "$LOG" 2>&1 || problem "update.sh couldn't pull the latest code (ran the code already there)."
    NIGHTLY_UPDATED=1 exec sh "./$(basename "$0")" "$@"
fi
if [ -n "$RARECANDY_PROFILE" ]; then
    EXPORT_OUT="$(mktemp)" || exit 1
    python3 missing_cards.py --profile "$RARECANDY_PROFILE" > "$EXPORT_OUT" 2>&1
    status=$?
    cat "$EXPORT_OUT" >> "$LOG"
    # missing_cards.py carries on without the MEGA Dream ex finishes when
    # the RareCandy login has expired (both of its messages for that say
    # "--headful") or when that export keeps failing for another reason.
    if grep -q '^\[export\].*--headful' "$EXPORT_OUT"; then
        problem "RareCandy login needed: it ran without the MEGA Dream ex finishes. Run missing_cards.py with --headful to sign in again."
    fi
    failed="$(grep -m1 '^\[export\] The export with MEGA Dream ex finishes failed [0-9]* times' "$EXPORT_OUT")"
    if [ -n "$failed" ]; then
        problem "the RareCandy export with MEGA Dream ex finishes kept failing, though the login is fine, so it ran without the finishes: ${failed#\[export\] }"
    fi
    [ "$status" -eq 0 ] || problem "missing_cards.py --profile $RARECANDY_PROFILE failed (exit $status), so missing_cards.csv wasn't updated."
    rm -f "$EXPORT_OUT"
fi
# Keep the Cardmarket wants lists in the data folder's cardmarket/ in step
# with the missing cards: the whole list and one per set, both the cards the
# report lists (missing_cards.csv), then just the MEGA Dream ex reverse holos
# (additionals_wants.txt, from missing_prints.csv).
python3 wants_list.py >> "$LOG" 2>&1 || problem "wants_list.py failed (exit $?), so the Cardmarket wants list wasn't updated."
python3 wants_list.py --split-sets >> "$LOG" 2>&1 || problem "wants_list.py --split-sets failed (exit $?), so the per-set Cardmarket wants lists weren't updated."
python3 wants_list.py --additionals-only --out "$DATA_DIR/cardmarket/additionals_wants.txt" >> "$LOG" 2>&1 || problem "wants_list.py --additionals-only failed (exit $?), so the reverse holo wants list wasn't updated."
./arrived_emails.sh >> "$LOG" 2>&1 || problem "arrived_emails.sh failed (exit $?)."
publishing=""
if [ -n "$CLOUDFLARE_API_TOKEN" ] || grep -q '^CLOUDFLARE_API_TOKEN=' "$DATA_DIR/.env" 2>/dev/null; then
    publishing=1
fi
# Upload once before the search too: the new missing cards and spares go
# online straight away (with last night's prices), however long the shops
# take, and the agent profile the Shopify catalog search needs is up.
if [ -n "$publishing" ]; then
    ./publish.sh >> "$LOG" 2>&1 || problem "publish.sh failed before the search (exit $?)."
fi
# -u keeps its results and progress lines from being cut into each other.
log_lines="$(wc -l < "$LOG")"
python3 -u price_search.py --cache-ttl 0 >> "$LOG" 2>&1 || problem "price_search.py failed (exit $?)."
# Keep tonight's prices and what's owned: the next run overwrites the CSVs.
python3 value_history.py >> "$LOG" 2>&1 || problem "value_history.py failed (exit $?), so tonight's prices may not be in value_history.db."
search_log() { tail -n "+$((log_lines + 1))" "$LOG"; }
# A shop whose searches fail doesn't fail the whole run, so look for them in
# its summary ("  japan2uk: 11 offer(s), 4 set(s) failed") and in the line
# for the spares' and owned cards' prices.
failed="$(search_log | sed -n \
    -e 's/^  \([a-z0-9_]*\): [0-9]* [a-z]*(s), \([0-9]*\) set(s) failed$/\1 (\2)/p' \
    -e 's/^Wrote [0-9]* spare price(s) (\([0-9]*\) set(s) failed) to .*/spare prices (\1)/p' \
    -e 's/^Wrote [0-9]* owned price(s) (\([0-9]*\) set(s) failed) to .*/owned prices (\1)/p' |
    paste -sd, - | sed 's/,/, /g')"
if [ -n "$failed" ]; then
    reason="$(search_log | grep -m1 '^\[[a-z0-9_]*\] .*: search failed: ')"
    problem "some set searches failed, so prices are missing from the pages. Sets failed per marketplace: $failed. First error: $reason"
fi
if [ -n "$publishing" ]; then
    ./publish.sh >> "$LOG" 2>&1 || problem "publish.sh failed (exit $?), so the pages online weren't updated."
fi
./alert_email.sh >> "$LOG" 2>&1
