// Reads the open Health tab into a list of everything it marks as not fine. Used by ../health.py, which sets HEALTH_LINES.
// The last block takes ANY other red text on the page, so a kind of trouble nobody listed here is still reported.
import fs from "node:fs";
export default async ({ page, base }) => {
  await page.goto(base + "/health", { waitUntil: "networkidle", timeout: 45000 });
  await page.waitForSelector(".hx-verdict", { timeout: 30000 });
  await page.waitForTimeout(1500);
  const got = await page.evaluate(() => {
    const t = (e) => (e?.textContent || "").replace(/\s+/g, " ").trim(), all = (q) => [...document.querySelectorAll(q)];
    const lines = [], add = (where, name, status, detail = "") => lines.push({ where, name, status, detail });
    for (const r of all(".hx-ptab tbody tr")) { const c = [...r.children].map(t); add("open problems", c[0], c[1], c[3]); }
    for (const d of all(".hx-ticks > div")) { const b = d.querySelector("b"); if (b?.classList.contains("red")) add("watchers", t(d).slice(t(b).length), t(b)); }
    for (const b of all(".hx-beat")) {
      const name = t(b.querySelector(".jn")), ls = t(b.querySelector(".ls"));
      if (b.querySelector(".jn.red")) add("jobs", name, "not ok", ls); else if (ls === "never") add("jobs", name, "never", ls);
    }
    const covered = ".hx-ptab, .hx-ticks, .hx-beat, .hx-verdict, .gc, .hx-alerts summary, .hx-alerts";
    const dials = new Set(all(".hx-row .nm").map((e) => e.parentElement));
    for (const e of all(".hx .red")) if (!e.closest(covered) && ![...dials].some((d) => d.contains(e))) add("elsewhere", t(e.closest(".hx-tile")?.querySelector(".lbl")) || "red text", t(e));
    return { lines, verdict: t(document.querySelector(".hx-verdict .st")), open: +t(all(".hx-verdict b")[0]), jobs: all(".hx-beat").length, dials: dials.size };
  });
  if (!got.dials || !got.jobs) throw new Error(`the Health tab drew ${got.dials} instruments and ${got.jobs} jobs; not a readable page`);
  const listed = got.lines.filter((l) => l.where === "open problems").length;
  if (listed !== got.open) throw new Error(`the page says ${got.open} open problems and lists ${listed}`);
  fs.writeFileSync(process.env.HEALTH_LINES, JSON.stringify(got));
};
