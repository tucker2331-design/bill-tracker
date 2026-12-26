// The one way the site reads a sheet tab: a time limit that covers the whole download, and one more try (retry.ts).
import { apiFetch } from "../state/auth";
import { READ_WAITS_S, retryableStatus, withRetry } from "./retry";

export interface SheetReply { ok: boolean; status: number; text: string }

export const READ_TIMEOUT_MS = 20_000;

export function readSheet(url: string, timeoutMs: number = READ_TIMEOUT_MS): Promise<SheetReply> {
  return withRetry(async () => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await apiFetch(url, { cache: "no-store", signal: ctrl.signal });
      return { ok: res.ok, status: res.status, text: res.ok ? await res.text() : "" };
    } catch (e) {
      if (ctrl.signal.aborted) throw new Error(`data request timed out after ${timeoutMs / 1000}s`, { cause: e });
      throw e;
    } finally {
      clearTimeout(timer);
    }
  }, (r) => retryableStatus(r.status), READ_WAITS_S);
}

/** The body, or an error naming the status. */
export async function readSheetText(url: string, timeoutMs?: number): Promise<string> {
  const r = await readSheet(url, timeoutMs);
  if (!r.ok) throw new Error(`gviz fetch failed: HTTP ${r.status}`);
  return r.text;
}
