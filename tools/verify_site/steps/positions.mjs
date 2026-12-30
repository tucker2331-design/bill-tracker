// Run after a change to positions: node tools/verify_site/run.mjs --state VA --dist web/dist --out <folder> --pages /war-room --steps tools/verify_site/steps/positions.mjs
// Sets, changes, stars and removes a position the way a person does, on the throwaway database, then looks at a phone.
export default async ({ page, base, shot }) => {
  const must = (ok, what) => { if (!ok) throw new Error(what); console.log(`  ok ${what}`); };
  const now = () => page.innerText(".pos-now b");
  const yes = async (label) => { await page.click(`.pos-ask button:has-text("${label}")`); await page.waitForSelector(".pos-ask", { state: "detached" }); };
  const pick = async (meaning) => { await page.click(".pos-now .gtoggle"); await page.click(`.pos-opt:has-text("${meaning}")`); };
  await page.goto(`${base}/war-room`, { waitUntil: "networkidle" });
  const [HREF, NEXT] = await page.locator("a.wl-card").evaluateAll((x) => x.slice(0, 2).map((e) => e.getAttribute("href")));   // the first live bill on the list, in any state
  console.log(`  bill ${HREF}`);
  await page.goto(base + HREF, { waitUntil: "networkidle" });
  must(await now() === "No position set", "a new bill has no position");
  await page.click(".pos-inv"); await shot("ask_involved"); await yes("Mark involved");
  must(await now() === "Watching", "marking it involved starts it at Watching");
  await pick("We'd back it with changes."); await shot("ask_change");
  await page.click('.pos-ask button:has-text("Cancel")');
  must(await now() === "Watching", "Cancel changes nothing");
  await page.click(`.pos-opt:has-text("We'd back it with changes.")`); await yes("Change position");
  must(await now() === "Support if amended", "a confirmed change shows");
  must(/★ Involved · Support if amended/i.test(await page.innerText(".bv-pos")), "the line under the title shows the star with its word");
  await page.click("text=History"); await page.waitForSelector(".pos-hist li");
  const lines = await page.locator(".pos-hist li > span:first-child").allInnerTexts();
  must(JSON.stringify(lines) === JSON.stringify(["Watching → Support if amended", "No position → Watching · Marked involved"]), `history reads ${lines.join(" | ")}`);
  await page.click(".pos-now .gtoggle"); await shot("bill_page_desktop");
  await page.setViewportSize({ width: 390, height: 844 });
  must(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "the phone page doesn't scroll sideways");
  await page.locator(".pos").scrollIntoViewIfNeeded(); await shot("bill_page_phone");
  await page.setViewportSize({ width: 1280, height: 900 });
  // a question left open on one bill must not follow the person to another: a yes there would change the wrong bill
  const go = async (h) => { await page.evaluate((x) => { history.pushState({}, "", x); dispatchEvent(new PopStateEvent("popstate")); }, h); await page.waitForTimeout(400); };
  await go(NEXT); await go(HREF); await page.click(".pos-inv");
  must(await page.locator(".pos-ask").count() === 1, "a question is open on the first bill");
  await page.goBack(); await page.waitForTimeout(400);
  must(page.url().endsWith(NEXT) && await page.locator(".pos-ask").count() === 0, "Back to the other bill closes it");
  await page.goto(`${base}/war-room`, { waitUntil: "networkidle" });
  await page.click('.wl-head button:has-text("Involved")'); await page.waitForTimeout(500);
  await shot("list_involved");
  const cards = await page.locator(".wl-card").evaluateAll((a) => a.map((x) => x.getAttribute("href")));
  must(cards.length === 1 && cards[0] === HREF, `the Involved filter shows only that bill (${cards.length})`);
  await page.click('.wl-head button:text-is("Support")'); await page.waitForTimeout(500);
  must((await page.locator(".wl-card").count()) === 0, "the Support filter does not");
  await page.goto(base + HREF, { waitUntil: "networkidle" });
  await page.click("text=Remove position"); await yes("Remove position");
  must(await now() === "No position set" && await page.innerText(".pos-inv b") === "Not involved", "removing clears both");
};
