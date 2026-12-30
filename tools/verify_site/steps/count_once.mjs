// A failed load waiting to be reported is counted once, and never lost: with two open tabs sharing what is held, when the
// server's answer to a report is lost on the way back, and when another tab's load fails while a report is on its way
// (all three Codex, PR 437).
export default async ({ page, base }) => {
  const c = page.context(); let posts = 0, loseAnswer = false, during = null;
  let n = 0; const run = Date.now();
  const plant = (p) => p.evaluate((id) => localStorage.setItem("bt.trouble." + id, `${Date.now()}|Sheet1|gaveup`), `verify-${run}-${++n}`);
  await c.route(/api\/trouble/, async (r) => {
    posts++;
    if (during) { const p = during; during = null; await plant(p); }
    await new Promise((ok) => setTimeout(ok, 1500));
    if (!loseAnswer) return r.continue();
    loseAnswer = false; await r.fetch(); await r.abort();      // the server has it; the page never hears
  });
  const open = async (p) => { await p.goto(base + "/calendar", { waitUntil: "networkidle" }); await p.waitForTimeout(4000); };   // a full load: the page may report again
  const counted = () => page.evaluate(async () => (await (await fetch("/api/health")).json()).reads_24h.gaveup);
  const held = () => page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("bt.trouble")).length);
  const must = async (what, want) => {
    const got = [await counted(), await held()];
    if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`${what}: [counted, still held] is ${JSON.stringify(got)}, not ${JSON.stringify(want)}`);
  };
  await open(page); const p2 = await c.newPage(); await open(p2);
  await plant(page); await Promise.all([open(page), open(p2)]);
  await must("two tabs", [1, 0]);
  loseAnswer = true; await plant(page); await open(page);
  await must("a lost answer", [2, 1]);
  await open(page);
  await must("sent again after it", [2, 0]);
  during = p2; await plant(page); await open(page);
  await must("a failure in another tab while a report is on its way", [3, 1]);
  await open(page);
  await must("and it goes with the next one", [4, 0]);
  if (posts < 5) throw new Error(`only ${posts} reports were sent: this test proved nothing`);
};
