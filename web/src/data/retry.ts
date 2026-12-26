// One hiccup must not leave a screen stuck (audit #211). A tab left open for days wakes before the network does, and
// Google Sheets drops or stalls a read now and then; before this, one failed first read stayed on screen until someone
// refreshed by hand, or showed as "Alert history: unreadable" on Health. Kept free of imports so a bare-node test runs it.

/** Seconds before each new try. After the last one the failure is real and the caller shows it. */
export const READ_WAITS_S = [0.8];
export const START_WAITS_S = [1, 2, 4];        // sign-in and team checks: the app cannot open without them
/** The bill data's own background retries after an error is on screen; the last wait repeats while the tab is open. */
export const RECOVER_WAITS_S = [5, 15, 30, 60];

/** Worth another try: too many requests, or the server's own failure. A refusal (401, 403, 404) is an answer. */
export const retryableStatus = (status: number): boolean => status === 429 || status >= 500;

const sleep = (s: number) => new Promise<void>((ok) => setTimeout(ok, s * 1000));

/** Run `once`; if it throws, or `again(result)` says so, wait and run it again. The last result or error is returned as is. */
export async function withRetry<T>(once: () => Promise<T>, again: (r: T) => boolean, waits: readonly number[],
                                   wait: (s: number) => Promise<void> = sleep): Promise<T> {
  for (let i = 0; ; i++) {
    const last = i >= waits.length;
    try {
      const r = await once();
      if (last || !again(r)) return r;
      console.warn(`read failed; trying again in ${waits[i]}s (${i + 1} of ${waits.length})`);
    } catch (e) {
      if (last) throw e;
      console.warn(`read failed; trying again in ${waits[i]}s (${i + 1} of ${waits.length})`, e);
    }
    await wait(waits[i]);
  }
}
