"""A yes on a motion that stops a bill is a no on the bill; a yes on a bill that lost is still a yes (review pattern #84)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from transcript_party import STOPS  # noqa: E402

FLIP = ["H Tabled in Education (12-Y 9-N)", "S Passed by indefinitely in Finance (9-Y 6-N)", "S Continued to next session in Rules (15-Y 0-N)",
        "H Subcommittee recommends laying on the table (6-Y 2-N)", "S Incorporated by Agriculture (SB1-X) (14-Y 0-N)"]
KEEP = ["S Failed to report (defeated) in Courts of Justice (6-Y 8-N)", "H Read third time and defeated by House (45-Y 52-N)",
        "S Defeated by Senate (18-Y 20-N)", "H Subcommittee failed to recommend reporting (4-Y 4-N)", "S Reported from Education (12-Y 3-N)"]
bad = [d for d in FLIP if not STOPS.search(d)] + [d for d in KEEP if STOPS.search(d)]
print("FAIL" if bad else "ok", len(FLIP) + len(KEEP), "vote descriptions", bad)
sys.exit(bool(bad))
