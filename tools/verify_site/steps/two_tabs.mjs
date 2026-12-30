// Two open tabs share the list of failed loads waiting to be reported: each failure must reach the server once (Codex, PR 437).
export default async ({ page, base }) => {
  const c = page.context(); let posts = 0;
  await c.route(/api\/trouble/, async (r) => { posts++; await new Promise((ok) => setTimeout(ok, 1500)); await r.continue(); });
  await page.goto(base + "/", { waitUntil: "networkidle" });
  const p2 = await c.newPage(); await p2.goto(base + "/", { waitUntil: "networkidle" });
  await page.waitForTimeout(2500); posts = 0;
  await page.evaluate(() => localStorage.setItem("bt.trouble", JSON.stringify({ "Sheet1|gaveup": 1 })));
  await Promise.all([page, p2].map((p) => p.goto(base + "/calendar", { waitUntil: "networkidle" })));   // a full load: each tab may tell again
  await page.waitForTimeout(5000);
  const h = await page.evaluate(async () => (await (await fetch("/api/health")).json()).reads_24h);
  const left = await page.evaluate(() => localStorage.getItem("bt.trouble"));
  await p2.close();
  if (h.gaveup !== 1 || posts !== 1 || left) throw new Error(`one failure: ${posts} report(s), counted ${h.gaveup} time(s), still held: ${left}`);
};
