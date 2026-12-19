#!/usr/bin/env python3
"""The legislator page's District section reads one static file per state and chamber, written here from the census
build (tools/districts/build_profiles.py -> tools/historical_cache/census/district_profiles.json + district_shapes.json).

    python3 tools/districts/export_web.py          # every state in the build
    python3 tools/districts/export_web.py --check  # exit 1 if a committed file differs from what this would write

Output: web/districts/<st>/<lower|upper>.json. The site's build copies only ITS state's folder (web/vite.config.ts),
so a state's site never ships another state's data, however many states are built (Standard #6).

Never partial (Standard #2): a state is written only when every district on the map has a profile and every profile
has a shape, and the state's own totals (the comparison column) are present. Anything else stops the export with the
reason; nothing is filled in or skipped.

Census district codes are kept as the census writes them ("072"); the page matches a member's district by its
number with leading zeros dropped on both sides, never by name.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
CENSUS = os.path.join(ROOT, "tools", "historical_cache", "census")
OUT = os.path.join(ROOT, "web", "districts")
VERSION = 1
SOURCE = ("Census ACS 2020–2024 5-year estimates (state legislative districts); Census 2024 district maps; "
          "NCES public schools 2024–25; CMS nursing homes and hospitals (Oct 2026)")


class ExportError(Exception):
    pass


def _measure(m: Dict[str, Any]) -> List[Any]:
    """[count, of, moe, rough] — the share is count / of, worked out on the page (one source of truth)."""
    return [m["count"], m["of"], m["moe"], 1 if m.get("unreliable") else 0]


def _inverse(lower: Dict[str, Any]) -> Dict[str, List[List[Any]]]:
    """Upper district -> [[lower district, residents in common], ...], largest first: the same tract estimate as the
    lower chamber's overlap, read the other way (the build keeps pairs of 50+ residents)."""
    inv: Dict[str, List[List[Any]]] = {}
    for d, row in lower.items():
        for u, n in row.get("senate_overlap") or []:
            inv.setdefault(u, []).append([d, n])
    for u in inv:
        inv[u].sort(key=lambda x: (-x[1], x[0]))
    return inv


def build(profiles: Dict[str, Any], shapes: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """{"<st>/<chamber>.json": payload} for every state in the build."""
    measures = [{"k": k, "label": v["label"], "of": v["of"]} for k, v in profiles["measures"].items()]
    keys = [m["k"] for m in measures]
    out: Dict[str, Dict[str, Any]] = {}
    for st, S in profiles["states"].items():
        sw = S.get("statewide")
        if not sw:
            raise ExportError(f"{st}: no statewide totals (the ACS state row is missing from the cache)")
        state = {"people": sw["people"], "median_income": sw["median_income"],
                 "m": {k: [sw[k]["count"], sw[k]["of"]] for k in keys}}
        lower = S["chambers"]["lower"]["districts"]
        inv = _inverse(lower)
        for ch, C in S["chambers"].items():
            paths, dims = shapes[st][ch]
            rows = C["districts"]
            if set(paths) != set(rows):
                raise ExportError(f"{st} {ch}: map and profiles disagree — only on the map {sorted(set(paths) - set(rows))[:5]}, "
                                  f"only in profiles {sorted(set(rows) - set(paths))[:5]}")
            dist = {}
            for d, r in sorted(rows.items()):
                missing = [k for k in keys if k not in r]
                if missing:
                    raise ExportError(f"{st} {ch} {d}: no {missing}")
                dist[d] = {"people": r["people"], "median_income": r["median_income"],
                           "m": {k: _measure(r[k]) for k in keys},
                           "places": r["places"],
                           "counties": r["local"].get("counties", []),
                           "schools": r["local"].get("school_districts", []),
                           "overlap": (r.get("senate_overlap") or []) if ch == "lower" else inv.get(d, [])}
            out[f"{st.lower()}/{ch}.json"] = {
                "v": VERSION, "state": st, "chamber": ch, "source": SOURCE, "measures": measures, "statewide": state,
                "hospitals_not_placed": C["hospitals_by_zip"]["zip_spans_districts"],
                "map": {"w": dims["w"], "h": dims["h"], "paths": paths}, "districts": dist}
    return out


def _dump(payload: Dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False, sort_keys=True) + "\n"


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if a committed file differs from a fresh export")
    a = ap.parse_args(argv)
    with open(os.path.join(CENSUS, "district_profiles.json"), encoding="utf-8") as f:
        profiles = json.load(f)
    with open(os.path.join(CENSUS, "district_shapes.json"), encoding="utf-8") as f:
        shapes = json.load(f)
    try:
        files = build(profiles, shapes)
    except ExportError as e:
        print(f"DATA_ANOMALY: {e}", file=sys.stderr)
        return 1
    stale = []
    for rel, payload in sorted(files.items()):
        path = os.path.join(OUT, rel)
        text = _dump(payload)
        if a.check:
            try:
                with open(path, encoding="utf-8") as f:
                    if f.read() != text:
                        stale.append(rel)
            except FileNotFoundError:
                stale.append(rel)
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote web/districts/{rel}: {len(payload['districts'])} districts, {len(text) // 1024} KB")
    if stale:
        print(f"stale (re-run tools/districts/export_web.py): {stale}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
