/** The on-time start of the daily jobs (worker/daily.js). Run: node worker/test_daily.mjs — GitHub is a stand-in, no network. */
import { DAILY_JOBS, inWindow, startDaily } from "./daily.js";
let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : ` (got ${JSON.stringify(got)}, want ${JSON.stringify(want)})`}`);
  ok ? pass++ : fail++;
};
const at = (s) => Date.parse(s);
const env = { BILL_TRACKER_STATE: "VA", GH_DISPATCH_TOKEN: "T" };

/** GitHub: keeps the runs it was asked to start. `finish` = how a started run ends. */
function github({ finish = "success", runs = [], down = false, refuse = false } = {}) {
  const g = { runs, starts: [], clock: 0 };
  g.fetch = async (url, init = {}) => {
    if (init.method === "POST") {
      if (refuse) return { status: 422, text: async () => "no" };
      g.starts.push([new Date(g.clock).toISOString().slice(11, 16), JSON.parse(init.body)]);
      g.runs.push({ created_at: new Date(g.clock).toISOString(), event: "workflow_dispatch", display_title: "PA · Votes · Update · live write", head_branch: "main", conclusion: finish });
      return { status: 204, text: async () => "" };
    }
    return down ? { ok: false, status: 502 } : { ok: true, json: async () => ({ workflow_runs: g.runs }) };
  };
  return g;
}
/** Every quarter-hour tick from `from` for `hours`, minus those `lost`. */
async function ticks(g, from, hours, { jobs, lost = () => false } = {}) {
  const out = [];
  for (let t = at(from); t < at(from) + hours * 3.6e6; t += 9e5) if (!lost(t)) { g.clock = t; out.push(await startDaily(env, t, g.fetch, jobs)); }
  return out;
}
const origLog = console.log, origErr = console.error; const errs = [];
const quiet = async (f) => { console.log = () => {}; console.error = (...a) => errs.push(a.join(" ")); try { return await f(); } finally { console.log = origLog; console.error = origErr; } };

let g = github();
await quiet(() => ticks(g, "2027-01-09T00:00:00Z", 24));
is("a whole day of ticks starts the job once, at 5:45 Eastern", g.starts, [["10:45", { ref: "main", inputs: { mode: "scheduled" } }]]);
g = github();
await quiet(() => ticks(g, "2027-07-09T00:00:00Z", 72));
is("in summer time too, once each day", g.starts.map((s) => s[0]), ["09:45", "09:45", "09:45"]);
g = github();
await quiet(() => ticks(g, "2027-01-09T00:00:00Z", 24, { lost: (t) => t < at("2027-01-09T11:10:00Z") }));
is("a lost tick is made good by the next one", g.starts.map((s) => s[0]), ["11:15"]);
g = github({ runs: [{ created_at: "2027-01-09T10:40:00Z", event: "schedule", display_title: "PA · Votes · Update · live write", head_branch: "main", conclusion: null }] });
await quiet(() => ticks(g, "2027-01-09T00:00:00Z", 24));
is("GitHub's own clock was first and is still running: nothing more is started", g.starts, []);
g = github({ finish: "failure" });
await quiet(() => ticks(g, "2027-01-09T00:00:00Z", 24));
is("a failed run is not started over and over", g.starts.length, 1);
g = github({ finish: "cancelled" });
await quiet(() => ticks(g, "2027-01-09T10:30:00Z", 1));
is("a run cancelled in line is started again", g.starts.map((s) => s[0]), ["10:45", "11:00", "11:15"]);
g = github({ runs: [{ created_at: "2027-01-09T10:40:00Z", event: "workflow_dispatch", display_title: "PA · Votes · Update · test run", head_branch: "main", conclusion: "success" }] });
await quiet(() => ticks(g, "2027-01-09T10:45:00Z", 0.25));
is("a test run is not today's run", g.starts.length, 1);

g = github({ down: true });
let r = await quiet(() => ticks(g, "2027-01-09T10:45:00Z", 0.25));
is("GitHub's list unreadable: nothing started, and said so", [g.starts, r[0].failed, errs.some((e) => e.startsWith("daily_failed"))], [[], ["forecast_log.yml: run list HTTP 502"], true]);
g = github({ refuse: true });
r = await quiet(() => ticks(g, "2027-01-09T10:45:00Z", 0.25));
is("a refused start is a named failure", r[0].failed, ["forecast_log.yml: start HTTP 422 no"]);
g = github();
await quiet(async () => { await startDaily({ ...env, BILL_TRACKER_STATE: "PA" }, at("2027-01-09T10:45:00Z"), g.fetch); await startDaily({ BILL_TRACKER_STATE: "VA" }, at("2027-01-09T10:45:00Z"), g.fetch); });
is("only Virginia's Worker, and only with its token", g.starts, []);

const night = { wf: "night.yml", zone: "America/New_York", from: "22:30", until: "23:45", mode: "scheduled" };       // the shape Virginia's will have
g = github();
await quiet(() => ticks(g, "2027-01-09T12:00:00Z", 48, { jobs: [night] }));
is("a night job starts once a night, before midnight Eastern", g.starts.map((s) => s[0]), ["03:30", "03:30"]);
is("windows stay inside one day", DAILY_JOBS.every((j) => j.from < j.until && inWindow(j, at("2027-01-09T10:45:00Z"))), true);

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
