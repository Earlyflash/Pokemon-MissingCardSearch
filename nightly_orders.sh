#!/bin/sh
# Has Claude Code read the last fortnight's order confirmations from your
# email and add their cards to ordered.txt in ~/PokemonData (or
# $POKEMON_DATA_DIR), using order_emails_prompt.txt. Needs the claude CLI,
# logged in, with your email connected (Microsoft 365 by default; set
# ORDER_EMAIL_TOOLS to another connector's tool names). Claude may only read
# email, read the data folder, edit ordered.txt and look cards up on TCGdex.
# Run it before nightly_search.sh (see "Running it overnight" in README.md).
# It first pulls the latest code (update.sh) and restarts itself to run it;
# set NIGHTLY_NO_UPDATE=1 to skip that.
# A card it adds in another language than Japanese or English (a Korean
# copy bought by mistake, say) goes in nightly_problems.txt, so it's emailed.
# So does a card it could only add by name, with no card id: until that's
# filled in, the card is still searched for and could be bought twice.
# Claude is stopped after ORDER_EMAIL_TIMEOUT (default 20m) so a hung run
# can't hold up the search, and the log (logs/nightly_orders.log in the data
# folder) keeps its last LOG_LINES (default 5000) lines.
REPO="$(cd "$(dirname "$0")" && pwd)" || exit 1
DATA_DIR="${POKEMON_DATA_DIR:-$HOME/PokemonData}"
LOG_DIR="$DATA_DIR/logs"
mkdir -p "$LOG_DIR" || exit 1
cd "$DATA_DIR" || exit 1
CLAUDE="${CLAUDE:-$(command -v claude || echo "$HOME/.local/bin/claude")}"
EMAIL_TOOLS="${ORDER_EMAIL_TOOLS:-mcp__claude_ai_Microsoft_365__outlook_email_search mcp__claude_ai_Microsoft_365__read_resource}"
# A leading "//" makes a permission path absolute.
DATA_RULE="/$(pwd -P)"
LOG="$LOG_DIR/nightly_orders.log"
# Problems are emailed by nightly_search.sh (alert_email.sh) after it runs.
PROBLEMS="$LOG_DIR/nightly_problems.txt"
# Logs used to be at the top of the data folder: carry them over once.
for old in nightly_orders.log nightly_problems.txt; do
    [ -f "$DATA_DIR/$old" ] && cat "$DATA_DIR/$old" >> "$LOG_DIR/$old" && rm -f "$DATA_DIR/$old"
done
problem() { echo "$(date '+%Y-%m-%d %H:%M') nightly_orders: $*" >> "$PROBLEMS"; }
if [ -f "$LOG" ]; then
    tail -n "${LOG_LINES:-5000}" "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi
[ -z "$NIGHTLY_UPDATED" ] && echo "=== $(date '+%Y-%m-%d %H:%M') order emails" >> "$LOG"
if [ -z "$NIGHTLY_NO_UPDATE$NIGHTLY_UPDATED" ]; then
    # sh reads this file as it goes, so carry on in the updated copy, not this one.
    sh "$REPO/update.sh" >> "$LOG" 2>&1 || problem "update.sh couldn't pull the latest code (ran the code already there)."
    NIGHTLY_UPDATED=1 exec sh "$REPO/$(basename "$0")" "$@"
fi
# What ordered.txt held before, to find the lines this run adds.
BEFORE="$(mktemp)" || exit 1
trap 'rm -f "$BEFORE"' EXIT
cp ordered.txt "$BEFORE" 2>/dev/null || : > "$BEFORE"
{
    # shellcheck disable=SC2086  # EMAIL_TOOLS is a list
    timeout "${ORDER_EMAIL_TIMEOUT:-20m}" "$CLAUDE" -p "$(cat "$REPO/order_emails_prompt.txt")" \
        --allowedTools $EMAIL_TOOLS "Read($DATA_RULE/**)" \
        "Edit($DATA_RULE/ordered.txt)" \
        "WebFetch(domain:api.tcgdex.net)"
    status=$?
    [ "$status" -eq 124 ] && echo "Stopped after ${ORDER_EMAIL_TIMEOUT:-20m}."
    [ "$status" -eq 0 ] || problem "reading order emails with Claude failed (exit $status$([ "$status" -eq 124 ] && echo ", timed out")); see nightly_orders.log."
    # Keep it in order date, shop and order number order, new orders included.
    python3 "$REPO/ordered.py" sort "$DATA_DIR/ordered.txt"
} >> "$LOG" 2>&1
# The collection is Japanese and English, so a new card in another language
# (Cardmarket's "- Korean -") is most likely a slip: flag it while the order
# can still be cancelled. Cancelled lines start with "#", so skip those.
LANGUAGES='Korean|Chinese|German|French|Italian|Spanish|Portuguese|Dutch|Polish|Russian|Thai|Indonesian'
[ -f ordered.txt ] && grep -v '^#' ordered.txt | grep -vxFf "$BEFORE" | grep -iwE "$LANGUAGES" |
while IFS= read -r line; do
    printf '%s nightly_orders: a card in another language (not Japanese or English) was ordered; cancel it if that was a slip: %s\n' \
        "$(date '+%Y-%m-%d %H:%M')" "$line" >> "$PROBLEMS"
done
# A card saved with no card id could be bought again before it's noticed.
UNNUMBERED="$(python3 "$REPO/ordered.py" unnumbered "$DATA_DIR/ordered.txt" 2>> "$LOG")" ||
    problem "couldn't check ordered.txt for orders without a card number; see nightly_orders.log."
[ -n "$UNNUMBERED" ] && printf '%s\n' "$UNNUMBERED" | grep -vxFf "$BEFORE" |
while IFS= read -r line; do
    printf '%s nightly_orders: an order was saved without a card number, so the card could be bought twice; put its card id at the start of its line in ordered.txt: %s\n' \
        "$(date '+%Y-%m-%d %H:%M')" "$line" >> "$PROBLEMS"
done
exit 0
