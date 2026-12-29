// Run after a change to bill links or the meeting schedule: node tools/verify_site/run.mjs --state PA --dist web/dist-pa --out <folder> --pages /search --steps tools/verify_site/steps/links_and_schedule.mjs
// The run itself ends "FAIL steps" listing console errors for the schedule reads this breaks on purpose; read the PASS / WRONG lines.
// Settings: BILL (a bill id of that state).
const BILL = process.env.BILL ?? "HB1";
export default async ({ page, base, shot }) => {
  const res = [], say = (n, ok, x = "") => { res.push(ok); console.log(ok ? "PASS" : "WRONG", n, ok ? "" : x); };
  const body = async () => (await page.innerText("body")).replace(/\s+/g, " ");
  const card = page.getByRole("dialog");
  // 1. a bill opened from a shared link, in a new tab with nothing behind it
  for (const how of ["back link", "Escape"]) {
    await page.goto("about:blank"); await page.goto(`${base}/bills/${BILL.toLowerCase()}`); await card.waitFor({ timeout: 30000 });
    const back = await card.locator(".wb-back").innerText();
    if (how === "back link") { say("the back link names Search, not the bill itself", /Search/.test(back), back); await shot("shared-link"); await card.locator(".wb-back").click(); }
    else await page.keyboard.press("Escape");
    await card.waitFor({ state: "detached", timeout: 5000 }).catch(() => {});
    say(`closing with ${how} lands on Search`, page.url() === `${base}/search`, page.url());
  }
  // 2. a link to a bill this session does not have
  await page.goto(`${base}/bills/HB99999`);
  say("a bill not in the list says so", await page.getByText("HB99999 is not in this session's bill list.").waitFor({ timeout: 15000 }).then(() => true, () => false), (await body()).slice(0, 200));
  await shot("not-in-list");
  // 3. the schedule cannot be read, then can
  let down = true;
  await page.route(/tab=Sheet1(?!.*range)/, (r) => (down ? r.abort("internetdisconnected") : r.continue()));
  await page.goto(`${base}/bills/${BILL}`); await card.waitFor();
  const row = card.locator(".metarow", { hasText: "Next meeting" });
  await row.getByText("Couldn't load").waitFor({ timeout: 15000 }).catch(() => {});
  say("an unread schedule is not 'None scheduled'", !/None scheduled/.test(await row.innerText()), await row.innerText());
  await shot("schedule-down");
  await page.goto(`${base}/calendar`); await page.getByText("Couldn't load the calendar").waitFor({ timeout: 15000 });
  down = false;
  say("the Calendar recovers by itself", await page.locator(".cal-title").waitFor({ timeout: 20000 }).then(() => true, () => false), (await body()).slice(0, 200));
  await shot("calendar-recovered");
  if (res.includes(false)) throw new Error(`${res.filter((x) => !x).length} of ${res.length} wrong`);
};
