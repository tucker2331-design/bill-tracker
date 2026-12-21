/** District lookup tests. Run: node worker/test_districts.mjs */
import { lookupDistricts, parseGeocoder, MAX_ADDRESS } from "./districts.js";
import { teamGateFor } from "./team.js";

let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : ` (got ${JSON.stringify(got)}, want ${JSON.stringify(want)})`}`);
  ok ? pass++ : fail++;
};

// The shape the Census returned for the Virginia State Capitol (a public building), trimmed to what we read.
const capitol = { result: { addressMatches: [{ geographies: {
  "2024 State Legislative Districts - Upper": [{ SLDUST: "014", BASENAME: "14" }],
  "2024 State Legislative Districts - Lower": [{ SLDLST: "078", BASENAME: "78" }],
  "119th Congressional Districts": [{ CD119: "04", BASENAME: "4" }],
  "Counties": [{ BASENAME: "Richmond" }],
} }] } };
is("capitol parses", parseGeocoder(capitol), { house: "78", senate: "14", congress: "4", vintage: "2024" });
is("no match -> null", parseGeocoder({ result: { addressMatches: [] } }), null);
is("partial kept", parseGeocoder({ result: { addressMatches: [{ geographies: {
  "2024 State Legislative Districts - Lower": [{ SLDLST: "005" }] } }] } }), { house: "5", senate: null, congress: null, vintage: "2024" });

const logs = [];
const realErr = console.error;
console.error = (...a) => logs.push(a.join(" "));
const ADDR = "123 Secret Lane, Somewhere VA";
const ok = (data) => async (url) => { ok.url = url; return { ok: true, status: 200, json: async () => data }; };
let r = await lookupDistricts({ address: ADDR }, ok(capitol));
is("200 with districts", [r.status, r.body.house, r.body.senate], [200, "78", "14"]);
is("address goes only to the Census", ok.url.startsWith("https://geocoding.geo.census.gov/"), true);
is("answer never echoes the address", JSON.stringify(r.body).includes("Secret"), false);
r = await lookupDistricts({ address: "  " }, ok(capitol));
is("blank -> 400", r.status, 400);
r = await lookupDistricts({ address: "x".repeat(MAX_ADDRESS + 1) }, ok(capitol));
is("too long -> 400", r.status, 400);
r = await lookupDistricts(null, ok(capitol));
is("no body -> 400", r.status, 400);
r = await lookupDistricts({ address: ADDR }, async () => { throw new Error(`fetch failed for ${ADDR}`); });
is("unreachable -> 502", [r.status, r.body.category], [502, "API_FAILURE"]);
r = await lookupDistricts({ address: ADDR }, async () => ({ ok: false, status: 503, json: async () => ({}) }));
is("HTTP error -> 502", r.status, 502);
r = await lookupDistricts({ address: ADDR }, async () => ({ ok: true, status: 200, json: async () => { throw new Error("x"); } }));
is("non-JSON -> 502 DATA_ANOMALY", [r.status, r.body.category], [502, "DATA_ANOMALY"]);
r = await lookupDistricts({ address: ADDR }, ok({ result: { addressMatches: [] } }));
is("no match -> 404", r.status, 404);
console.error = realErr;
is("the address is never logged", logs.some((l) => l.includes("Secret")), false);
is("failures are logged with a category", logs.filter((l) => /API_FAILURE|DATA_ANOMALY/.test(l)).length, 3);

// Open to any signed-in person (a newcomer fills districts before an admin has added them), like /me.
is("gate: open to a non-member", teamGateFor("/districts", { membership: "not_member" }), null);

console.log(`\n${pass} passed, ${fail} failed`);
if (fail) process.exit(1);
