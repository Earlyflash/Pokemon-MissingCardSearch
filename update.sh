#!/bin/sh
# Brings this checkout up to date with its remote: a fast-forward pull (never
# a merge, so local changes or a diverged branch just stop it) and the
# vendored submodules to match. nightly_orders.sh and nightly_search.sh run
# it first, then restart themselves so the night's run is the new code. If
# it can't update (no network, local changes, ...) it says why and exits
# non-zero, and they carry on with the code already here.
cd "$(dirname "$0")" || exit 1
echo "--- updating $(git rev-parse --short HEAD 2>/dev/null)"
git pull --ff-only --quiet || { echo "git pull failed, so running the code already here."; exit 1; }
git submodule update --init --recursive --quiet || { echo "Couldn't update the submodules."; exit 1; }
echo "--- now at $(git log -1 --format='%h %s')"
