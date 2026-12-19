// Open tabs pick up a new release. Every 10 minutes while the tab is visible (and on coming back to it), the page
// re-reads the site's index.html and compares build stamps (data/release_rules.ts). When a newer release is live,
// the NEXT in-app navigation is a full page load instead of a history push, so the member lands on the new code
// at a moment they were leaving the screen anyway: no surprise reload mid-read, nothing typed is lost.
import { buildCommitOf, isNewRelease } from "../data/release_rules";

const CHECK_MS = 10 * 60_000;
let mine: string | null = null;
let waiting = false;
let started = false;

export const newReleaseWaiting = (): boolean => waiting;

export function startReleaseWatch(): () => void {
  if (started || typeof document === "undefined") return () => {};
  started = true;
  mine = buildCommitOf(document.documentElement.outerHTML);
  if (!mine) {
    console.warn("Release watch: this page carries no build stamp; an open tab will not pick up new releases");
    return () => {};
  }
  const check = async () => {
    if (waiting || document.visibilityState !== "visible") return;
    try {
      const res = await fetch("/", { cache: "no-store", credentials: "same-origin" });
      if (!res.ok) { console.warn(`Release watch: index read returned ${res.status}`); return; }
      const live = buildCommitOf(await res.text());
      if (!live) { console.warn("Release watch: the live index has no readable build stamp"); return; }
      if (isNewRelease(mine, live)) { waiting = true; console.info(`Release watch: ${live.slice(0, 7)} is live; next navigation loads it`); }
    } catch (e) {
      console.warn("Release watch: check failed", e);
    }
  };
  const id = setInterval(() => { void check(); }, CHECK_MS);
  const onVis = () => { void check(); };
  document.addEventListener("visibilitychange", onVis);
  return () => { clearInterval(id); document.removeEventListener("visibilitychange", onVis); started = false; };
}
