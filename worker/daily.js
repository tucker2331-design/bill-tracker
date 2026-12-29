/**
 * Starts the once-a-day jobs on time, from Cloudflare's clock (wrangler.toml [triggers], every 15 minutes).
 *
 * WHY: GitHub runs a daily schedule every day but typically 4.5 to 9 hours late (docs/knowledge/lis_api_safety.md). GitHub's own schedule stays on as the backup.
 * ONCE A DAY: from the job's hour until its window closes, each tick asks GitHub whether today's run was already started, and starts it only if not. So a tick that never came,
 * or a run that was cancelled while waiting in line, is made good 15 minutes later. The job itself then checks again (tools/forecast_log/once.py), which is what stops a second
 * run when GitHub's schedule fires later in the day. A run that failed isn't started again from here: it has told Slack, and GitHub's later start gives it one more try.
 * FAIL DIRECTION: if GitHub's list can't be read, nothing is started and the tick is recorded as failed; the next tick tries again, and the backup is still there.
 *
 * Uses what Virginia's ticks already use: the GH_DISPATCH_TOKEN secret, on Virginia's Worker only (worker/ticks.js). No new setting, key or cost.
 */
import { REPO, TICK_STATE, dispatchRequest } from "./ticks.js";

// `from` and `until` are wall-clock times in `zone`, on the same day. `mode` is the workflow's own input.
export const DAILY_JOBS = [
  { wf: "forecast_log.yml", zone: "America/New_York", from: "05:45", until: "09:00", mode: "scheduled" },
];
const LIVE = "live write";          // how forecast_log.yml's run-name marks a real run
const NEVER_RAN = ["cancelled", "skipped", "startup_failure", "stale"];

/** "2027-01-09" and "05:45" in `zone`. */
export function wallClock(ms, zone) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })
    .formatToParts(new Date(ms)).map((x) => [x.type, x.value]));
  return { day: `${p.year}-${p.month}-${p.day}`, time: `${p.hour}:${p.minute}` };
}

export const inWindow = (job, ms) => { const { time } = wallClock(ms, job.zone); return time >= job.from && time < job.until; };

/** Was today's real run already started (waiting, running or finished)? PURE. */
export function startedToday(runs, job, ms) {
  const { day } = wallClock(ms, job.zone);
  return runs.some((r) => r.head_branch === "main" && (r.event === "schedule" || String(r.display_title || "").endsWith(LIVE))
    && !NEVER_RAN.includes(r.conclusion) && wallClock(Date.parse(r.created_at), job.zone).day === day);
}

export async function startDaily(env, ms = Date.now(), fetchFn = fetch, jobs = DAILY_JOBS) {
  const out = { started: [], failed: [] };
  if (env.BILL_TRACKER_STATE !== TICK_STATE || !env.GH_DISPATCH_TOKEN) return out;      // worker/ticks.js says so in the log
  for (const job of jobs.filter((j) => inWindow(j, ms))) {
    try {
      const { url, init } = dispatchRequest(job.wf, env.GH_DISPATCH_TOKEN);
      const { Authorization, Accept, "User-Agent": agent } = init.headers;
      // only the last day's runs: the full list is over a megabyte, too much for the free plan's time limit
      const since = new Date(ms - 24 * 3.6e6).toISOString().slice(0, 19) + "Z";
      const list = await fetchFn(`https://api.github.com/repos/${REPO}/actions/workflows/${job.wf}/runs?branch=main&per_page=30&created=${encodeURIComponent(">=" + since)}`,
        { headers: { Authorization, Accept, "User-Agent": agent } });
      if (!list.ok) throw new Error(`run list HTTP ${list.status}`);
      const { workflow_runs: runs } = await list.json();
      if (!Array.isArray(runs)) throw new Error("run list has no workflow_runs");
      if (startedToday(runs, job, ms)) continue;
      const res = await fetchFn(url, { ...init, body: JSON.stringify({ ref: "main", inputs: { mode: job.mode } }) });
      if (res.status !== 204) throw new Error(`start HTTP ${res.status} ${(await res.text()).slice(0, 200)}`);
      out.started.push(job.wf);
    } catch (err) {
      out.failed.push(`${job.wf}: ${err && err.message ? err.message : String(err)}`);
    }
  }
  if (out.failed.length) console.error("daily_failed", out.failed.join(" | "));
  if (out.started.length) console.log(`daily: started ${out.started.join(", ")}`);
  return out;
}
