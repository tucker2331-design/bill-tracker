#!/usr/bin/env python3
"""Neighbourhood detail for every state legislative district: the large district map on the legislator page.

One file per district, web/districts/<st>/detail/<chamber>/<ddd>.json, holding what the approved page draws
(web/approved_designs/legislator_page, DETAIL): the district outline projected to a 1000-wide view, its census tracts
shaded by any measure, the "towns" drawn on top (the state's own local units: PA's townships and boroughs, Virginia's
counties and independent cities), the bordering districts, the places pinned on the map (public schools, colleges,
nursing homes, hospitals), the ZIP areas, and the county the district sits mostly in (the comparison column).

Nothing here names a member: who holds each seat comes from the Legislators tab at view time (members come and go; the
geography only changes at redistricting or a new census vintage). Re-run after either:
    python3 tools/districts/build_detail.py VA [PA CA]

Sources (federal, public domain, cached under tools/historical_cache/census/, see MANIFEST.json there):
  ACS 2020-24 5-year summary file rows for tracts, counties and PA county subdivisions (tools/districts/fetch_acs.py);
  Census 2024 cartographic boundaries 1:500k (sldl, sldu, tract, county, cousub); Census 2020 tract x 2024 district
  relationship files; NCES public schools 2024-25; NCES IPEDS 2024 institutions; CMS nursing homes and hospitals.

Standard #6: a state is a row in STATES below (FIPS, postal code, which census unit is its "town").
Standard #4: every place that cannot be put on the map is counted in `places_unplaced`; a tract with no census row
stops the build (a vintage mismatch), it is never drawn blank.
"""
from __future__ import annotations

import collections
import csv
import io
import json
import math
import os
import re
import sys
import zipfile

from shapely.geometry import Point, box
from shapely.ops import polylabel
from shapely.strtree import STRtree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
import build_profiles as bp  # noqa: E402

# postal -> (FIPS, the census layer that is the state's "town", its ACS summary-level prefix)
# PA: municipalities ARE county subdivisions (townships, boroughs, cities). VA: county subdivisions are magisterial
# districts nobody calls home; people name their county or independent city. CA: county subdivisions are statistical
# census county divisions; counties until cities (places, which leave gaps) are worked out.
STATES = {"PA": ("42", "cousub", "0600000"), "VA": ("51", "county", "0500000"), "CA": ("06", "county", "0500000")}
CHAMBERS = {"sldl": "lower", "sldu": "upper"}
LEVEL = {"sldl": "620L900", "sldu": "610U900"}
W = 1000.0
ASPECT = 1.45          # wider than tall: the map fits one desktop screen beside its side panel (approved v6)
PAD = 0.05             # 5% around the district
TOL_PX = 0.5           # outline simplification: half a pixel of the 1000-wide view. The approved page used a fixed
                       # 0.0001 degrees (~10 m), which is half a pixel for its small suburban district but draws a large
                       # rural district with 20x more points than the screen can show (VA measured: 17 MB for 140 files)
# NCES short school names, spelled out for a volunteer (the same school, the full words) — display only
ABBR = [(r"\bEl Sch\b", "Elementary School"), (r"\bSHS\b", "Senior High School"), (r"\bHS\b", "High School"),
        (r"\bMS\b", "Middle School")]
LEVEL_WORD = {"1": "4-year", "2": "2-year"}
CONTROL_WORD = {"1": "public", "2": "private nonprofit", "3": "private for-profit"}


def pack(m):
    """A measure block (build_profiles.measure_block) as arrays: {"p": people, "v": [[count, moe, of], ...] in the
    order of `keys` in the file, "mi": [median income or null, moe]}. A tract's block is 1.3 KB as objects and the
    page unpacks it (web/src/data/legislator_detail.ts), recomputing share and "rough estimate" with the same rule."""
    if m is None:
        return None
    return {"p": m["people"], "v": [[m[k]["count"], m[k]["moe"], m[k]["of"]] for k in bp.MEASURES],
            "mi": [m["median_income"]["value"], m["median_income"]["moe"]]}


def colleges(postal):
    """[(name, lon, lat, what)] degree-granting, active institutions (NCES IPEDS 2024 directory) + unplaced count."""
    out, bad = [], 0
    with zipfile.ZipFile(os.path.join(bp.C, "dl", "ipeds_hd2024.zip")) as z:
        for r in csv.DictReader(io.TextIOWrapper(z.open("HD2024.csv"), encoding="latin-1")):
            r = {k.lstrip("\ufeff"): v for k, v in r.items()}
            if r["STABBR"] != postal or r["DEGGRANT"] != "1" or r["CYACTIVE"] != "1":
                continue
            try:
                lon, lat = float(r["LONGITUD"]), float(r["LATITUDE"])
            except ValueError:
                bad += 1
                continue
            what = " ".join(x for x in (LEVEL_WORD.get(r["ICLEVEL"], ""), CONTROL_WORD.get(r["CONTROL"], "")) if x)
            out.append((r["INSTNM"], lon, lat, what))
    return out, bad


class View:
    """The district's bounds padded and widened to ASPECT, projected equirectangular (cos(lat) scaled), 1000 wide."""

    def __init__(self, g):
        minx, miny, maxx, maxy = g.bounds
        px, py = (maxx - minx) * PAD, (maxy - miny) * PAD
        minx, miny, maxx, maxy = minx - px, miny - py, maxx + px, maxy + py
        self.k = math.cos(math.radians((miny + maxy) / 2))
        w_, h_ = (maxx - minx) * self.k, (maxy - miny)
        if w_ / h_ < ASPECT:
            grow = (h_ * ASPECT / self.k - (maxx - minx)) / 2
            minx, maxx = minx - grow, maxx + grow
        else:
            grow = (w_ / ASPECT - h_) / 2
            miny, maxy = miny - grow, maxy + grow
        self.minx, self.maxy = minx, maxy
        self.s = W / ((maxx - minx) * self.k)
        self.h = round((maxy - miny) * self.s, 1)
        self.box = box(minx, miny, maxx, maxy)

    def pt(self, x, y):
        return (round((x - self.minx) * self.k * self.s, 1), round((self.maxy - y) * self.s, 1))

    def path(self, g):
        g = g.simplify(TOL_PX / self.s, preserve_topology=True)      # self.s = pixels per degree
        polys = [g] if g.geom_type == "Polygon" else [p for p in getattr(g, "geoms", []) if p.geom_type == "Polygon"]
        out = []
        for p in polys:
            for ring in [p.exterior, *p.interiors]:
                cs = [self.pt(*c) for c in ring.coords]
                ded = [cs[0]] + [c for a, c in zip(cs, cs[1:]) if c != a]
                if len(ded) >= 3:
                    out.append("M" + "L".join(f"{x},{y}" for x, y in ded) + "Z")
        return "".join(out)

    def label(self, g):
        host = max(getattr(g, "geoms", [g]), key=lambda p: p.area)
        lp = polylabel(host, tolerance=0.0005) if host.geom_type == "Polygon" else host.representative_point()
        return list(self.pt(lp.x, lp.y))


def build_state(postal, only_chamber=None):
    st, town_layer, town_lev = STATES[postal]
    bp.resolve_label_lines(bp.shells())
    acs = bp.load_acs()
    tracts = bp.read_shapes(st, "tract")
    towns = [(r, g) for r, g in bp.read_shapes(st, town_layer) if not r["NAME"].startswith("County subdivisions not defined")]
    counties = {r["GEOID"]: (r, g) for r, g in bp.read_shapes(st, "county")}
    tract_tree, town_tree = STRtree([g for _, g in tracts]), STRtree([g for _, g in towns])
    fac, unplaced = bp.facilities(st, postal)
    col, col_bad = colleges(postal)
    if col_bad:
        unplaced["colleges_no_location"] = col_bad
    zips_all = json.load(open(os.path.join(bp.C, "zip_to_district.json"), encoding="utf-8"))[postal]
    prof = json.load(open(os.path.join(bp.C, "district_profiles.json"), encoding="utf-8"))["states"][postal]["chambers"]
    # The page's "other chamber overlap" row (data key senate_overlap, the approved page's name for it): a House
    # district lists the Senate districts it shares residents with (the profile build); a Senate district lists the
    # House districts, the same tract estimate read the other way, as the chamber files do (export_web._inverse).
    from export_web import _inverse
    other_overlap = {"lower": {d: r.get("senate_overlap", []) for d, r in prof["lower"]["districts"].items()},
                     "upper": _inverse(prof["lower"]["districts"])}
    county_block = {}
    report = {}
    for ch, chamber in CHAMBERS.items():
        if only_chamber and chamber != only_chamber:
            continue
        shapes = bp.read_shapes(st, ch)
        geo = {bp.district_of(r): g for r, g in shapes}
        dist_tree = STRtree(list(geo.values()))
        dist_keys = list(geo.keys())
        part = collections.defaultdict(dict)
        for r in bp.rel(st, ch, "tract20"):
            a, t = float(r["AREALAND_PART"] or 0), float(r["AREALAND_TRACT_20"] or 0)
            if a > 0 and t > 0:
                part[r[f"GEOID_{ch.upper()}2024_20"][2:]][r["GEOID_TRACT_20"]] = a / t
        out_dir = os.path.join(ROOT, "web", "districts", postal.lower(), "detail", chamber)
        os.makedirs(out_dir, exist_ok=True)
        sizes, not_drawn, not_drawn_max = [], 0, 0.0
        for d, me in sorted(geo.items()):
            v = View(me)
            o = {"keys": list(bp.MEASURES), "view": {"w": W, "h": v.h}, "me": v.path(me), "tracts": [], "towns": [], "neighbors": []}
            # tracts in the district (relationship file), clipped to it
            by_county = collections.Counter()
            for i in tract_tree.query(me, predicate="intersects"):
                r, g = tracts[int(i)]
                gid = r["GEOID"]
                if gid not in part[d]:          # touches the outline but has no land in the district (relationship file)
                    continue
                vals = acs.get("1400000US" + gid)
                if vals is None:
                    raise SystemExit(f"DATA_ANOMALY: no ACS row for tract {gid} ({postal} {ch} {d}) — vintage mismatch?")
                clip = g.intersection(me)
                if clip.is_empty:               # land in the district per the 2020 file, none on the 1:500k map: counted below
                    continue
                m = bp.measure_block(vals)
                by_county[gid[:5]] += m["people"] * part[d][gid]
                o["tracts"].append({"id": gid, "name": r.get("NAMELSAD") or ("Census Tract " + r["NAME"]),
                                    "part": round(part[d][gid], 3), "path": v.path(clip), "c": list(v.pt(*clip.representative_point().coords[0])), "m": pack(m),
                                    "_g": clip})
            if not o["tracts"]:
                raise SystemExit(f"DATA_ANOMALY: {postal} {ch} {d} has no tracts — relationship file and shapes disagree")
            # towns in view: drawn, and counted as the district's when they hold more than 2% of the TOWN's land or of the
            # DISTRICT's. The second half matters: a small district wholly inside a big city holds under 2% of it, and
            # five Philadelphia districts had no town at all until 2026-12-29.
            for i in town_tree.query(v.box, predicate="intersects"):
                r, g = towns[int(i)]
                if not g.area:              # measured 2026-12-20: 0 of PA's 2,572 and VA's 133 shapes have no area
                    raise SystemExit(f"DATA_ANOMALY: {postal} town {r['GEOID']} has no area — the shape file is damaged")
                shared = g.intersection(me).area
                inside = shared / g.area
                ours = inside > 0.02 or shared / me.area > 0.02
                vis = g.intersection(v.box)
                host = g.intersection(me) if ours else vis
                vals = acs.get(town_lev + "US" + r["GEOID"])
                o["towns"].append({"id": r["GEOID"], "name": r["NAMELSAD"], "inside": round(inside, 3), "path": v.path(vis),
                                   "c": v.label(host), "m": pack(bp.measure_block(vals)) if (vals and ours) else None,
                                   "_g": g, "_ours": ours})
            drawn = {t["id"] for t in o["tracts"]}
            # a tract the relationship file puts in the district but the map cannot draw (a sliver on the 1:500k
            # shapes): counted and listed, never silently left off. Its residents are in the district's own figures.
            o["tracts_not_drawn"] = sorted([[gid, round(p, 4)] for gid, p in part[d].items() if gid not in drawn],
                                           key=lambda x: -x[1])
            missing_town = [t["name"] for t in o["towns"] if t["_ours"] and t["m"] is None]
            if missing_town:
                raise SystemExit(f"DATA_ANOMALY: no ACS row for {missing_town} ({postal} {d})")
            # each tract -> the town holding most of its in-district area (tooltip wording only)
            for t in o["tracts"]:
                inner = [tw for tw in o["towns"] if tw["_ours"]]
                if not inner:                # every district lies in some town: none means the shapes disagree
                    raise SystemExit(f"DATA_ANOMALY: {postal} {ch} {d} lies in no town")
                t["town"] = max(inner, key=lambda tw: tw["_g"].intersection(t["_g"]).area)["name"]
            # bordering districts (touching, not overlapping), labelled in their own free space
            for i in dist_tree.query(v.box, predicate="intersects"):
                n = dist_keys[int(i)]
                g = geo[n]
                if n == d or g.distance(me) > 1e-6 or (not g.touches(me) and g.intersection(me).area > 0):
                    continue
                vis = g.intersection(v.box)
                free = vis.difference(me.buffer(0.012))
                o["neighbors"].append({"d": n, "path": v.path(vis), "c": v.label(free if not free.is_empty else vis)})
            # the county most of the district's residents live in (comparison column)
            cfips = by_county.most_common(1)[0][0]
            if cfips not in county_block:
                cv = acs.get("0500000US" + cfips)
                if cv is None:
                    raise SystemExit(f"DATA_ANOMALY: no ACS row for county {cfips}")
                county_block[cfips] = {"name": counties[cfips][0]["NAMELSAD"], "m": pack(bp.measure_block(cv))}
            o["county"] = county_block[cfips]
            o["note"] = {"tracts_partial": [t["id"] for t in o["tracts"] if t["part"] < 0.98]}
            # places inside the district
            o["places"] = []
            for kind, name, lon, lat, extra in fac:
                if lon is None or not me.contains(Point(lon, lat)):
                    continue
                nm = name.title() if name.isupper() else name
                if kind == "schools":
                    for a, b in ABBR:
                        nm = re.sub(a, b, nm)
                o["places"].append({"kind": kind, "name": nm, "xy": list(v.pt(lon, lat)),
                                    **({"beds": extra["beds"]} if "beds" in extra else {})})
            for name, lon, lat, what in col:
                if me.contains(Point(lon, lat)):
                    o["places"].append({"kind": "colleges", "name": name, "xy": list(v.pt(lon, lat)), "what": what})
            o["places_unplaced"] = dict(unplaced)
            o["zips"] = sorted([[z, f] for z, hits in zips_all[chamber].items() for dd, f in hits if dd == d],
                               key=lambda x: (-x[1], x[0]))
            # the district's own census row (exact denominators) + its places, local governments and senate overlap,
            # from the profile build. Not "member": who holds the seat comes from the Legislators tab at view time.
            dp = prof[chamber]["districts"][d]
            o["district"] = {"m": pack(dp), "places": dp["places"], "local": dp["local"],
                             "senate_overlap": other_overlap[chamber].get(d, [])}
            for t in o["tracts"] + o["towns"]:
                t.pop("_g")
                t.pop("_ours", None)
            not_drawn += len(o["tracts_not_drawn"])
            not_drawn_max = max([not_drawn_max] + [x[1] for x in o["tracts_not_drawn"]])
            body = json.dumps(o, separators=(",", ":"))
            with open(os.path.join(out_dir, f"{d}.json"), "w", encoding="utf-8") as f:
                f.write(body)
            sizes.append(len(body))
        report[chamber] = {"districts": len(sizes), "bytes_total": sum(sizes), "bytes_max": max(sizes),
                           "tracts_not_drawn": not_drawn, "tracts_not_drawn_max_share": round(not_drawn_max, 4)}
    return report, dict(unplaced)


def main(argv):
    states = [a.upper() for a in argv] or ["VA"]
    for postal in states:
        if postal not in STATES:
            raise SystemExit(f"unknown state {postal}: add it to STATES (FIPS, town layer, ACS level)")
        rep, unplaced = build_state(postal)
        print(postal, json.dumps(rep), "unplaced:", unplaced)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
