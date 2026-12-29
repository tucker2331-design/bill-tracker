/** The district neighbourhood files (tools/districts/build_detail.py) unpack into the approved page's DETAIL shape
 *  (web/src/data/legislator_detail.ts). The golden is the APPROVED DEMO's own tract: its census block, packed the way the
 *  builder packs, must come back as the demo has it (share to the demo's 4 decimals, rough flag exact). */
import fs from "node:fs";
import { unpack, unpackDetail, DETAIL_KEYS } from "/tmp/legislator_detail.mjs";
let pass = 0, fail = 0;
const ok = (n, c, why = "") => { console.log(`  ${c ? "ok  " : "FAIL"} ${n}${c ? "" : " — " + why}`); c ? pass++ : fail++; };
const html = fs.readFileSync("web/approved_designs/legislator_page/v10.html", "utf8");
const DETAIL = JSON.parse(html.match(/const DETAIL = (\{.*?\});\n/s)[1]);
const keys = Object.keys(DETAIL.tracts[0].m).filter((k) => !["people", "median_income"].includes(k));
// the builder's order (build_profiles.MEASURES), read from a real file, not restated here
const va = JSON.parse(fs.readFileSync("web/districts/va/detail/lower/001.json", "utf8"));
ok("a real file names the same 16 measures as the demo", va.keys.length === 16 && [...va.keys].sort().join() === [...keys].sort().join(), va.keys.join());
for (const t of DETAIL.tracts) {
  const m = t.m, packed = { p: m.people, v: va.keys.map((k) => [m[k].count, m[k].moe, m[k].of]), mi: [m.median_income.value, m.median_income.moe] };
  const u = unpack(packed, va.keys);
  const bad = va.keys.filter((k) => u[k].count !== m[k].count || u[k].of !== m[k].of || u[k].unreliable !== m[k].unreliable
    || (m[k].share == null ? u[k].share != null : Math.abs(u[k].share - m[k].share) > 5e-5));
  ok(`demo tract ${t.id} round-trips`, !bad.length && u.people === m.people && u.median_income.value === m.median_income.value, bad.join());
}
ok("a block with no denominator has no share", unpack({ p: 0, v: va.keys.map(() => [0, 0, 0]), mi: [null, 0] }, va.keys)[va.keys[0]].share === null);
ok("a count of 0 is never a rough estimate", unpack({ p: 5, v: va.keys.map(() => [0, 9, 5]), mi: [null, 0] }, va.keys)[va.keys[0]].unreliable === false);
let threw = false; try { unpack({ p: 1, v: [[1, 1, 1]], mi: [1, 1] }, va.keys); } catch { threw = true; }
ok("a block with the wrong number of measures fails loudly", threw);
const d = unpackDetail(va);
ok("a real file unpacks with every part the page reads", DETAIL_KEYS.every((k) => k in d) && d.tracts.every((t) => t.m && typeof t.m.people === "number"));
ok("the district row carries its own denominators", typeof d.district.children.of === "number" && Array.isArray(d.district.senate_overlap));
// a town is the district's when it holds over 2% of the town's land OR of the district's (tools/districts/build_detail.py):
// five Philadelphia districts, under 2% of the city each, had no town until 2026-12-29 and their members' pages failed
const districtFiles = ["va", "pa"].flatMap((st) => ["lower", "upper"].flatMap((ch) => fs.readdirSync(`web/districts/${st}/detail/${ch}`).map((f) => `web/districts/${st}/detail/${ch}/${f}`)));
const lost = districtFiles.filter((f) => { const x = JSON.parse(fs.readFileSync(f, "utf8")); const has = new Set(x.towns.filter((t) => t.m).map((t) => t.name)); return !has.size || x.tracts.some((t) => !has.has(t.town)); });
ok(`every tract of all ${districtFiles.length} districts names a town the page lists with figures`, districtFiles.length === 393 && !lost.length, lost.join(", "));
threw = false; try { unpackDetail({ ...va, tracts: undefined, keys: va.keys }); delete va.zips; unpackDetail(va); } catch { threw = true; }
ok("a file missing a part fails loudly", threw);
// every committed district file: the same keys, every tract unpacks, no tract left undrawn
let files = 0, bad = [];
for (const st of fs.readdirSync("web/districts")) for (const ch of ["lower", "upper"]) {
  const dir = `web/districts/${st}/detail/${ch}`; if (!fs.existsSync(dir)) continue;
  for (const f of fs.readdirSync(dir)) {
    files++; const x = JSON.parse(fs.readFileSync(`${dir}/${f}`, "utf8"));
    try { const y = unpackDetail(x); if (!y.tracts.length || x.tracts_not_drawn.length) bad.push(`${st}/${ch}/${f}`); } catch (e) { bad.push(`${st}/${ch}/${f}: ${e.message}`); }
  }
}
ok(`every committed district file unpacks with its tracts drawn (${files} files)`, files > 0 && !bad.length, bad.slice(0, 3).join("; "));
console.log(`\n${pass} pass, ${fail} fail`); process.exit(fail ? 1 : 0);
