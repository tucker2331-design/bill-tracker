// The one way the site reads a sheet tab: a time limit that covers the whole download, and one more try (retry.ts).
import { apiFetch } from "../state/auth";
import { note, tell } from "../state/trouble";
import { READ_WAITS_S, retryableStatus, withRetry } from "./retry";

export interface SheetReply { ok: boolean; status: number; text: string }

export const READ_TIMEOUT_MS = 20_000;

/** The tab a read is for: what a failure is counted under. */
const tabOf = (url: string) => new URLSearchParams(url.split("?")[1] ?? "").get("tab") || "unknown";

export async function readSheet(url: string, timeoutMs: number = READ_TIMEOUT_MS): Promise<SheetReply> {
  const what = tabOf(url);
  let missed = 0;   // tries that never got an answer from our server, so it could not count them
  try {
    const r = await withRetry(async () => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), timeoutMs);
      try {
        const res = await apiFetch(url, { cache: "no-store", signal: ctrl.signal });
        return { ok: res.ok, status: res.status, text: res.ok ? await res.text() : "" };
      } catch (e) {
        missed++;
        if (ctrl.signal.aborted) throw new Error(`data request timed out after ${timeoutMs / 1000}s`, { cause: e });
        throw e;
      } finally {
        clearTimeout(timer);
      }
    }, (x) => retryableStatus(x.status), READ_WAITS_S);
    if (retryableStatus(r.status)) note(what, "gaveup"); else { if (missed) note(what, "unreached"); if (r.ok) void tell(); }
    return r;
  } catch (e) {
    note(what, "gaveup");
    throw e;
  }
}

/** The body, or an error naming the status. */
export async function readSheetText(url: string, timeoutMs?: number): Promise<string> {
  const r = await readSheet(url, timeoutMs);
  if (!r.ok) throw new Error(`gviz fetch failed: HTTP ${r.status}`);
  return r.text;
}
