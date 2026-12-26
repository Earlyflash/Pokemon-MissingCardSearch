#!/bin/sh
# Emails you when the overnight run has gone wrong, so failures aren't
# silent. nightly_orders.sh and nightly_search.sh add a line per problem to
# logs/nightly_problems.txt in ~/PokemonData (or $POKEMON_DATA_DIR);
# nightly_search.sh runs this at the end, which sends the lines with the end
# of the log and clears the file once the email has gone. Like the deals
# email, it sends through Claude Code and your Microsoft 365 email, and
# Claude may only send email and look up your address. ALERT_EMAIL_TO (or
# else DEALS_EMAIL_TO, default your own address) and ALERT_EMAIL_TOOLS can
# go in the environment or the data folder's .env. If it can't send, the
# problems stay in the file and go out with the next night's email.
REPO="$(cd "$(dirname "$0")" && pwd)" || exit 1
DATA_DIR="${POKEMON_DATA_DIR:-$HOME/PokemonData}"
cd "$DATA_DIR" || exit 1
PROBLEMS="$DATA_DIR/logs/nightly_problems.txt"
LOG="$DATA_DIR/logs/nightly_search.log"
CLAUDE="${CLAUDE:-$(command -v claude || echo "$HOME/.local/bin/claude")}"

[ -s "$PROBLEMS" ] || exit 0

# Take settings from .env; variables already set in the environment win.
if [ -f "$DATA_DIR/.env" ]; then
    while IFS='=' read -r key value; do
        case "$key" in
            ALERT_EMAIL_TO|ALERT_EMAIL_TOOLS|DEALS_EMAIL_TO|DEALS_EMAIL_TOOLS)
                eval "[ -n \"\${$key}\" ] || export $key=\"\$value\"" ;;
        esac
    done < "$DATA_DIR/.env"
fi
TO="${ALERT_EMAIL_TO:-${DEALS_EMAIL_TO:-me}}"
EMAIL_TOOLS="${ALERT_EMAIL_TOOLS:-${DEALS_EMAIL_TOOLS:-mcp__claude_ai_Microsoft_365__outlook_send_mail mcp__claude_ai_Microsoft_365__get_me}}"

echo "=== $(date '+%Y-%m-%d %H:%M') problem alert email"
if [ ! -x "$CLAUDE" ]; then
    echo "No claude CLI at $CLAUDE; not emailing the problems in $PROBLEMS."
    exit 1
fi
if grep -q 'RareCandy login' "$PROBLEMS"; then
    SUBJECT="Pokemon nightly run: RareCandy login needed"
elif grep -q 'a card in another language' "$PROBLEMS" && [ "$(grep -vc 'a card in another language' "$PROBLEMS")" -eq 0 ]; then
    SUBJECT="Pokemon nightly run: card ordered in another language"
elif [ "$(grep -vc -e 'a card in another language' -e 'saved without a card number' "$PROBLEMS")" -eq 0 ]; then
    SUBJECT="Pokemon nightly run: order saved without a card number"
else
    SUBJECT="Pokemon nightly run: something failed"
fi
OUT="$(mktemp)" || exit 1
trap 'rm -f "$OUT"' EXIT
PROMPT="$(cat "$REPO/alert_email_prompt.txt")

To: $TO
Subject: $SUBJECT
BODY START
The overnight run on $(hostname) hit these problems:

$(cat "$PROBLEMS")

To sign in to RareCandy again (from an ssh -X session):
  cd $REPO
  PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium CHROMIUM_FLAGS=--no-sandbox python3 missing_cards.py --profile ${RARECANDY_PROFILE:-<profile>} --headful

Last 40 lines of $LOG:
$(tail -n 40 "$LOG" 2>/dev/null)
BODY END"
# shellcheck disable=SC2086  # EMAIL_TOOLS is a list
timeout "${ALERT_EMAIL_TIMEOUT:-10m}" "$CLAUDE" -p "$PROMPT" --allowedTools $EMAIL_TOOLS > "$OUT"
cat "$OUT"
if grep -qx '[[:space:]]*SENT[[:space:]]*' "$OUT"; then
    : > "$PROBLEMS"
else
    echo "The problem alert wasn't sent; it'll be tried again after the next run."
    exit 1
fi
