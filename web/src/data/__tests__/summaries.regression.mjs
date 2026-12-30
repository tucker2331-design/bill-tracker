/**
 * REGRESSION TESTS: a bill's summary in a tab left open (2026-12-30).
 *
 * Run:  npm exec --prefix web -- vite build web --ssr src/data/__tests__/summaries.entry.mjs --outDir node_modules/.tmp/ssr_sum --logLevel warn
 *       node web/src/data/__tests__/summaries.regression.mjs
 */
import assert from "node:assert/strict";
import { loadSummary, __setIdentityForTest } from "../../../node_modules/.tmp/ssr_sum/summaries.entry.js";

__setIdentityForTest({ email: "a@example.org", name: "A" });
let text = "As introduced.", down = false, reads = 0;
globalThis.fetch = async () => {
  reads++;
  return down ? new Response("", { status: 404 })
    : new Response(`"Bill","Summary Type","Stage Rank","Summary"\n"HB1","SUMMARY AS INTRODUCED","1","${text}"\n`);
};
const shown = async (session, epoch) => { const r = await loadSummary(session, "HB1", epoch); return r.status === "ok" ? r.latest.text : r.status; };

assert.equal(await shown("20261", 1), "As introduced.");
text = "As passed.";
assert.equal(await shown("20261", 1), "As introduced.");
assert.equal(reads, 1, "the same data is read once");
assert.equal(await shown("20261", 2), "As passed.", "new data: the newer summary, without a reload");
down = true;
assert.equal(await shown("20261", 3), "As passed.", "a failed re-read keeps what was on screen");
assert.equal(await shown("20271", 3), "unavailable", "but never last session's bill of the same number");
down = false; text = "A different bill.";
assert.equal(await shown("20271", 3), "A different bill.", "and a failed read is asked again");
console.log("7 summary regressions passed");
