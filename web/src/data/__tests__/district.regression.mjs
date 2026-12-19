/**
 * District rules (legislator page, District section) — run against the REAL exported census files
 * (web/districts/<st>/<chamber>.json, tools/districts/export_web.py), not hand-made fixtures.
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/data/district_rules.ts /tmp/district_rules.mjs \
 *         && node web/src/data/__tests__/district.regression.mjs
 */
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  bordering, byDistance, centroid, inside, chamberFile, districtKey, findDistrict, gaps, labelPoint, overlaps, parseDistrictFile, pathBox, viewAround, FILE_VERSION,
} from "/tmp/district_rules.mjs";

let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

const root = fileURLToPath(new URL("../../../districts/", import.meta.url));
const read = (st, ch) => JSON.parse(readFileSync(`${root}${st}/${ch}.json`, "utf-8"));

// every exported file parses, and its chamber is checked
const states = readdirSync(root);
is("a file per built state", states.sort(), ["ca", "pa", "va"]);
for (const st of states) for (const ch of ["lower", "upper"]) {
  const f = read(st, ch);
  is(`${st} ${ch} parses`, parseDistrictFile(f, ch).status, "ok");
  is(`${st} ${ch} every map shape has a profile`, Object.keys(f.map.paths).sort(), Object.keys(f.districts).sort());
  is(`${st} ${ch} every path has a box`, Object.values(f.map.paths).every((p) => pathBox(p) !== null), true);
}
const vaL = read("va", "lower"), vaU = read("va", "upper"), paL = read("pa", "lower");
is("a file read as the wrong chamber is refused", parseDistrictFile(vaL, "upper"), { status: "unavailable", reason: "bad_file" });
is("another version is refused", parseDistrictFile({ ...vaL, v: FILE_VERSION + 1 }, "lower").status, "unavailable");
is("nothing is refused", parseDistrictFile(null, "lower").status, "unavailable");
is("a statewide without a measure is refused",
   parseDistrictFile({ ...vaL, statewide: { ...vaL.statewide, m: {} } }, "lower").status, "unavailable");

// matching by number: the census writes "072", the Legislators tab "72"
is("districtKey drops leading zeros", [districtKey("072"), districtKey("72"), districtKey(" 7 ")], ["72", "72", "7"]);
is("a named district compares as written", districtKey("Hillsborough 1"), "HILLSBOROUGH 1");
is("House is lower, Senate upper", [chamberFile("House"), chamberFile("Senate"), chamberFile("")], ["lower", "upper", null]);
const [code, row] = findDistrict(vaL, "72");
is("VA House 72 found by number", code, "072");
is("VA HD 72 residents (ACS 2020-24, B01003)", row.people, 92235);
is("no district 0", findDistrict(vaL, "0"), null);
is("a blank district finds nothing", findDistrict(vaL, ""), null);
is("every VA House district 1-100 is found",
   Array.from({ length: 100 }, (_, i) => findDistrict(vaL, String(i + 1)) !== null).every(Boolean), true);

// the state column: VA statewide 65+ = 1,453,743 of 8,705,170 (ACS 2020-24 state row)
is("VA statewide seniors", vaL.statewide.m.seniors, [1453743, 8705170]);
// the PA House 168 case from the approved v6 design (its numbers are the design's): farm jobs first, renters last
const pa168 = findDistrict(paL, "168")[1];
const g = gaps(paL, pa168);
is("biggest difference first (PA HD 168: farm jobs)", g[0].k, "farm_jobs");
is("smallest difference last (PA HD 168: renters)", g[g.length - 1].k, "renters");
is("PA HD 168 farm jobs: 44 of workers, rough", [g[0].count, g[0].rough], [44, true]);
// the state share is the ACS state row: 54,046 of 6,332,886 workers = 0.85% (the same as summing every House district).
// The v6 mockup showed 0.86%, from another total; the live page shows the sourced figure.
is("district and state shares (0.15% vs 0.85%)", [g[0].share.toFixed(4), g[0].state.toFixed(4)], ["0.0015", "0.0085"]);
is("all 16 measures", g.length, 16);
is("sorted by distance either way", g.every((x, i) => i === 0 || g[i - 1].far >= x.far), true);
// edge cases on a copy
const z = structuredClone(pa168);
z.m.farm_jobs = [0, 100, 5, 0];
is("a zero share where the state has some is the farthest", gaps(paL, z)[0].k, "farm_jobs");
// two zero shares (both infinitely far): file order between them, never a NaN comparator (Gemini #320)
const z2 = structuredClone(pa168);
z2.m.snap = [0, 100, 5, 0]; z2.m.seniors = [0, 100, 5, 0];
const order = paL.measures.map((m) => m.k).filter((k) => k === "snap" || k === "seniors");
is("the comparator never returns NaN (two infinite distances)", [byDistance(Infinity, 0, Infinity, 1), byDistance(Infinity, 3, Infinity, 1)], [-1, 2]);
is("farther sorts first", [byDistance(2, 0, 5, 1) > 0, byDistance(5, 0, 2, 1) < 0, byDistance(Infinity, 1, 2, 0) < 0], [true, true, true]);
is("two infinite distances keep the file's order", gaps(paL, z2).slice(0, 2).map((x) => x.k), order);
// "rough" is the census CV rule (margin / 1.645 / count > 0.30), not margin / count > 0.30 (Codex #320):
// PA HD 168 child poverty 462 +- 195 is a 42% margin, a CV of 0.26: not rough
is("462 +- 195 is not rough (CV 0.26)", [pa168.m.child_poverty.slice(0, 1)[0], pa168.m.child_poverty[2], g.find((x) => x.k === "child_poverty").rough], [462, 195, false]);
const cv = (c) => c[2] / 1.645 / c[0];
is("every PA House rough flag is exactly CV > 0.30", Object.values(paL.districts).every((d) =>
  paL.measures.every((m) => { const c = d.m[m.k]; return !c[0] || (c[3] === 1) === (cv(c) > 0.30); })), true);
const s0 = structuredClone(paL);
s0.statewide.m.veterans = [0, 1000];
is("a measure the state has none of goes last", gaps(s0, pa168).at(-1).k, "veterans");
z.m.snap = [5, 0, 1, 0];
is("no denominator: no share, not NaN", gaps(paL, z).find((x) => x.k === "snap").share, null);

// the other chamber's overlap, both ways (the Senate list is the House estimate read the other way)
is("House overlap lists Senate districts", row.overlap.length > 0, true);
const [sd] = row.overlap[0];
const back = findDistrict(vaU, sd)[1].overlap.find(([d]) => d === "072");
is("the Senate side lists the same House district with the same count", back, ["072", row.overlap[0][1]]);

// the map view
const b = pathBox("M10.0,20.0L30.5,5.0L40.0,60.0Z");
is("pathBox", b, { x0: 10, y0: 5, x1: 40, y1: 60 });
is("pathBox of nothing", pathBox(""), null);
const v = viewAround(pathBox(vaL.map.paths["072"]), vaL.map.w, vaL.map.h);
const mb = pathBox(vaL.map.paths["072"]);
is("the view contains the district", v.x0 <= mb.x0 && v.y0 <= mb.y0 && v.x1 >= mb.x1 && v.y1 >= mb.y1, true);
is("the view stays inside the state", v.x0 >= 0 && v.y0 >= 0 && v.x1 <= vaL.map.w + 1e-9 && v.y1 <= vaL.map.h + 1e-9, true);
const tiny = viewAround({ x0: 500, y0: 200, x1: 501, y1: 201 }, 1000, 440);
is("a speck of a district still gets a readable view (>= 8% of the state)", tiny.x1 - tiny.x0 >= 80, true);
const whole = viewAround({ x0: 0, y0: 0, x1: 1000, y1: 440 }, 1000, 440);
is("a district as big as the state: the whole state", [whole.x0, whole.y0, whole.x1, whole.y1], [0, 0, 1000, 440]);
is("overlaps", [overlaps({ x0: 0, y0: 0, x1: 2, y1: 2 }, { x0: 1, y0: 1, x1: 3, y1: 3 }),
                overlaps({ x0: 0, y0: 0, x1: 1, y1: 1 }, { x0: 2, y0: 2, x1: 3, y1: 3 })], [true, false]);
is("centroid of a square", centroid("M0,0L10,0L10,10L0,10Z"), [5, 5]);
is("centroid of the largest ring (an island is ignored)", centroid("M0,0L10,0L10,10L0,10ZM50,50L51,50L51,51Z"), [5, 5]);
is("centroid of nothing", centroid(""), null);
const donut = "M0,0L10,0L10,10L0,10ZM3,3L3,7L7,7L7,3Z";
is("even-odd: the hole is outside", [inside(1, 1, [[0,0,10,0,10,10,0,10]]), inside(5, 5, [[0,0,10,0,10,10,0,10],[3,3,3,7,7,7,7,3]])], [true, false]);
is("a ring around a hole: the label moves into the ring, not the hole", inside(...centroid(donut), [[0,0,10,0,10,10,0,10],[3,3,3,7,7,7,7,3]]), true);
const vaRings = (d) => vaL.map.paths[d].split("M").filter(Boolean).map((r) => r.match(/-?\d+(?:\.\d+)?/g).map(Number));
is("VA HD 55's number is inside HD 55, not in the HD 54 enclave", inside(...centroid(vaL.map.paths["055"]), vaRings("055")), true);
is("every VA House number sits inside its own district", Object.keys(vaL.map.paths).every((d) => inside(...centroid(vaL.map.paths[d]), vaRings(d))), true);
is("every VA House centroid lies inside its own box", Object.values(vaL.map.paths).every((p) => {
  const c = centroid(p), bb = pathBox(p); return c && c[0] >= bb.x0 && c[0] <= bb.x1 && c[1] >= bb.y0 && c[1] <= bb.y1; }), true);
is("a label inside the view", labelPoint([50, 50], { x0: 0, y0: 0, x1: 100, y1: 100 }), [50, 50]);
is("no label at the very edge (it would be cut)", labelPoint([99, 50], { x0: 0, y0: 0, x1: 100, y1: 100 }), null);
is("no label without a point", labelPoint(null, { x0: 0, y0: 0, x1: 100, y1: 100 }), null);

// bordering: two squares sharing an edge (as simplified separately: 0.5 apart), one far away
const sq = { a: "M0,0L10,0L10,10L0,10Z", b: "M10.5,0L20,0L20,10L10.5,10Z", c: "M50,50L60,50L60,60L50,60Z" };
is("a square beside it borders it; a far one does not", bordering(sq, "a", 1000), ["b"]);
is("bordering is symmetric here", bordering(sq, "b", 1000), ["a"]);
is("an unknown district borders nothing", bordering(sq, "zz", 1000), []);
const vaNb = bordering(vaL.map.paths, "072", vaL.map.w);
is("VA HD 72 borders a handful of districts, not the whole view", vaNb.length >= 4 && vaNb.length <= 12, true);
is("bordering is symmetric across every VA House pair", Object.keys(vaL.map.paths).every((d) =>
  bordering(vaL.map.paths, d, vaL.map.w).every((n) => bordering(vaL.map.paths, n, vaL.map.w).includes(d))), true);

// every district in every built state borders at least one other (an enclave borders its host through the host's hole:
// VA HD 54, Charlottesville, inside HD 55 — the export keeps holes for exactly this)
for (const st of states) for (const ch of ["lower", "upper"]) {
  const f = read(st, ch);
  const lonely = Object.keys(f.map.paths).filter((d) => bordering(f.map.paths, d, f.map.w).length === 0);
  is(`${st} ${ch}: no district without a neighbor`, lonely, []);
}
is("the enclave case", bordering(vaL.map.paths, "054", vaL.map.w), ["055"]);

console.log(`\ndistrict: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
