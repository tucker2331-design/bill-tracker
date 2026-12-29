#!/usr/bin/env python3
"""Is Open States a good enough source of Pennsylvania's member votes? Reads, compares, prints. Writes nothing.

  python3 tools/verification/pa_votes_probe.py 2025-2026 2026-11-09     # needs OPENSTATES_API_KEY: run it in Actions
Asks for the bills changed since the day given, checks every floor vote against PA's own feed, and says how far behind it is.
"""
import collections
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools", "text_corpus")]
from openstates import OpenStates, OpenStatesError  # noqa: E402
from legislators import pa_votes_feed as F  # noqa: E402
from states.pa_fetch import PoliteFetcher  # noqa: E402

BILL_TITLE = re.compile(r" - +([HS][BR]) (\d+) PN \d+")     # internal check only: which official votes name one bill


def main(session, since):
    client, pa = OpenStates(), PoliteFetcher(tempfile.mkdtemp())
    bills, mark, stopped = F.changed_bills(client, session, since, lost=(OpenStatesError, OSError))
    print("read up to", mark, stopped or "everything")
    rolls, n = F.roll_calls(bills)
    print(json.dumps({"bills_changed": len(bills), **n}, indent=1))
    print("bills by the day Open States last changed them:", sorted(collections.Counter(b["updated_at"][:10] for b in bills).items())[-15:])
    for kind in ("floor", "committee"):
        print(kind, "votes by day:", sorted(collections.Counter(r["date"][:10] for (k, _b), r in rolls.items() if k[0] == kind).items())[-10:])
    print("voters with no Open States id:", collections.Counter(who for r in rolls.values() for i, who, _o in r["ballots"] if not i).most_common(12))
    official = {}
    for ch in ("house", "senate"):
        official.update(F.official_floor(pa.get(F.RSS.format(chamber=ch))))
    have = {b["identifier"].replace(" ", "") for b in bills}
    named = {k: m[1] + m[2] for k, o in official.items() if (m := BILL_TITLE.search(o["title"]))}
    mine = [k for k, b in named.items() if b in have]       # only bills we asked about can be judged
    c = F.check_floor(rolls, {k: official[k] for k in mine}, mine)
    print(json.dumps({"official_votes_on_these_bills": c["official"], "matched": c["matched"], "different_tally": len(c["different"]),
                      "missing": [(k, official[k]["title"][:90]) for k in c["missing"]][:12], "missing_count": len(c["missing"])}, indent=1))
    print("requests:", client.budget_snapshot(), "PA feeds:", pa.requests_made)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
