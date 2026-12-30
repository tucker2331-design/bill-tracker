// A failed load waiting to be reported must be counted once: with two open tabs sharing the list, and when the server's
// answer to a report is lost on the way back, so the page sends it again (both Codex, PR 437).
export default async ({ page, base }) => {
  const c = page.context(); let posts = 0, loseAnswer = false;
  await c.route(/api\/trouble/, async (r) => {
    posts++;
    await new Promise((ok) => setTimeout(ok, 1500));
    if (!loseAnswer) return r.continue();
    loseAnswer = false; await r.fetch(); await r.abort();      // the server has it; the page never hears
  });
  const plant = () => page.evaluate(() => localStorage.setItem("bt.trouble", JSON.stringify({ "Sheet1|gaveup": 1 })));
  const open = async (p) => { await p.goto(base + "/calendar", { waitUntil: "networkidle" }); await p.waitForTimeout(4000); };   // a full load: the page may report again
  const counted = () => page.evaluate(async () => (await (await fetch("/api/health")).json()).reads_24h.gaveup);
  const held = () => page.evaluate(() => localStorage.getItem("bt.trouble") || localStorage.getItem("bt.trouble.sending"));
  const must = async (what, wantPosts, want) => {
    const got = [posts, await counted(), await held()];
    if (JSON.stringify(got) !== JSON.stringify([wantPosts, want, null])) throw new Error(`${what}: [reports, counted, still held] is ${JSON.stringify(got)}, not ${JSON.stringify([wantPosts, want, null])}`);
  };
  await open(page); const p2 = await c.newPage(); await open(p2);
  posts = 0; await plant(); await Promise.all([open(page), open(p2)]);
  await must("two tabs", 1, 1);
  await p2.close();
  posts = 0; loseAnswer = true; await plant(); await open(page); await open(page);
  await must("a lost answer", 2, 2);
};
