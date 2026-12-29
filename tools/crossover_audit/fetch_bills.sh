#!/bin/bash
# Fetch LIS bill-details pages via headless Chrome, one at a time, fewer than a dozen per job
# (docs/knowledge/lis_api_safety.md, "manual probe"). It ran 8 at once over ~2,000 pages in April 2026, before that limit.
#
# Usage: bash tools/crossover_audit/fetch_bills.sh /tmp/lis_audit/to_fetch.txt
#
# Outputs /tmp/lis_audit/<BILL>.html for each bill ID.
# Skips bills that already have a valid dump (≥15KB). Retries undersized dumps
# with a longer virtual-time-budget.

set -u

# Portable Chrome path. Override via env var, e.g.:
#   CHROME=/usr/bin/google-chrome bash tools/crossover_audit/fetch_bills.sh
CHROME="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
LIST="${1:-/tmp/lis_audit/to_fetch.txt}"
OUTDIR="/tmp/lis_audit"
MAX_PAGES=5      # each may be opened twice (the retry below), so ten at most
MIN_SIZE=15000

if [ ! -x "$CHROME" ]; then
    echo "ERROR: Chrome binary not found/executable at: $CHROME" >&2
    echo "Override with: CHROME=/path/to/chrome bash $0 ..." >&2
    exit 1
fi

if [ ! -f "$LIST" ]; then
    echo "ERROR: bill list not found: $LIST" >&2
    echo "Run: python3 tools/crossover_audit/build_universe.py" >&2
    exit 1
fi

count=$(grep -c . "$LIST")
if [ "$count" -gt "$MAX_PAGES" ]; then
    echo "ERROR: $count bills listed; the limit for a hand-run lookup is $MAX_PAGES (docs/knowledge/lis_api_safety.md)." >&2
    exit 1
fi

mkdir -p "$OUTDIR"

fetch_one() {
    local bill="$1"
    local out="$OUTDIR/${bill}.html"
    # Skip if already have a good dump
    if [ -f "$out" ]; then
        local existing
        existing=$(wc -c < "$out")
        if [ "$existing" -ge "$MIN_SIZE" ]; then
            echo "  ${bill}: skip (${existing}B cached)"
            return 0
        fi
    fi
    # Track Chrome exit status explicitly; a non-zero exit means the dump is
    # invalid even if the file was partially written. Retry once with a longer
    # budget, then mark the bill as failed so callers see it.
    local rc size
    "$CHROME" --headless=new --disable-gpu --virtual-time-budget=15000 \
        --dump-dom "https://lis.virginia.gov/bill-details/20261/${bill}" \
        > "$out" 2>/dev/null
    rc=$?
    size=$(wc -c < "$out")
    if [ "$rc" -ne 0 ] || [ "$size" -lt "$MIN_SIZE" ]; then
        "$CHROME" --headless=new --disable-gpu --virtual-time-budget=25000 \
            --dump-dom "https://lis.virginia.gov/bill-details/20261/${bill}" \
            > "$out" 2>/dev/null
        rc=$?
        size=$(wc -c < "$out")
    fi
    if [ "$rc" -ne 0 ]; then
        echo "  ${bill}: FAIL (Chrome rc=${rc}, ${size}B)" >&2
        return 1
    fi
    if [ "$size" -lt "$MIN_SIZE" ]; then
        echo "  ${bill}: UNDERSIZED (${size}B, likely hydration failure)" >&2
        return 1
    fi
    echo "  ${bill}: ${size}B"
}

export -f fetch_one
export OUTDIR CHROME MIN_SIZE

echo "Fetching $count bills, one at a time..."
xargs -P 1 -I {} bash -c 'fetch_one "$@"' _ {} < "$LIST"
echo "Done."
