#!/usr/bin/env python3
"""Rebuild the cached ACS tables (tools/historical_cache/census/acs5_2024_<table>.psv) from the Census Bureau's bulk
summary files. One national file per table is STREAMED and filtered line by line; nothing national is kept on disk.

Until 2026-12-20 the cache was filled by hand and this script did not exist, so nobody could re-run it or add a
geography. Now the geographies kept are listed here, in one place:

  040  the state row (the legislator page compares every figure with the state)
  050  counties (the page compares with the county; Virginia's "town" layer is its counties and independent cities)
  060  county subdivisions, only where the state's municipalities are county subdivisions (PA townships and boroughs)
  140  census tracts (the neighbourhood shading)
  610 / 620  state legislative districts, upper / lower

Usage: python3 tools/districts/fetch_acs.py [table ...]      (default: every table already cached)
Source (public domain): https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
C = os.path.abspath(os.path.join(HERE, "..", "historical_cache", "census"))
URL = "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-{t}.dat"
STATES = ("06", "42", "51")                       # CA, PA, VA (FIPS)
# GEO_ID prefixes kept: summary level + geographic component + "US" + state FIPS
KEEP = tuple(
    [f"0400000US{s}" for s in STATES]
    + [f"0500000US{s}" for s in STATES]
    + ["0600000US42"]                              # PA only: its municipalities are county subdivisions
    + [f"1400000US{s}" for s in STATES]
    + [f"610U900US{s}" for s in STATES]
    + [f"620L900US{s}" for s in STATES]
)


def fetch(table: str) -> dict:
    out = os.path.join(C, f"acs5_2024_{table}.psv")
    tmp = out + ".part"
    kept = 0
    with urllib.request.urlopen(URL.format(t=table), timeout=300) as r, open(tmp, "w", encoding="utf-8") as f:
        header = r.readline().decode("utf-8").rstrip("\r\n")
        if not header.startswith("GEO_ID|"):
            raise SystemExit(f"{table}: the file's first line is not a GEO_ID header: {header[:80]!r}")
        f.write(header + "\n")
        for raw in r:
            line = raw.decode("utf-8").rstrip("\r\n")
            if line.startswith(KEEP):
                f.write(line + "\n")
                kept += 1
    # every kept prefix must be present: a missing summary level means the file's layout changed, not "no data"
    with open(tmp, encoding="utf-8") as f:
        next(f)
        seen = {line[:11] for line in f}            # every KEEP prefix is exactly 11 characters
    missing = [p for p in KEEP if p not in seen]
    if missing:
        os.remove(tmp)
        raise SystemExit(f"{table}: no rows for {missing} — the summary file's layout changed; cache left as it was")
    os.replace(tmp, out)
    data = open(out, "rb").read()
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "rows": kept}


def main(argv: list[str]) -> int:
    tables = argv or sorted(fn[len("acs5_2024_"):-4] for fn in os.listdir(C) if fn.startswith("acs5_2024_") and fn.endswith(".psv"))
    man_path = os.path.join(C, "MANIFEST.json")
    man = json.load(open(man_path, encoding="utf-8"))
    for t in tables:
        info = fetch(t)
        man["files"][f"acs5_2024_{t}.psv"] = {"bytes": info["bytes"], "sha256": info["sha256"]}
        print(f"{t}: {info['rows']} rows, {info['bytes']} bytes")
    man["sources"]["acs5_2024_<table>.psv"]["note"] = (
        "filtered by tools/districts/fetch_acs.py to CA (06), PA (42), VA (51): the state (040), counties (050), "
        "PA county subdivisions (060), tracts (140) and state legislative districts (610/620); header kept.")
    with open(man_path, "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
