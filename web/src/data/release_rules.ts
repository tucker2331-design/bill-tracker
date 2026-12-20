// Which release a page is running. Every build stamps its index.html with <meta name="bt-build"> (vite.config.ts
// buildStamp; the site probe reads the same stamp). A tab left open keeps running the JavaScript it loaded, so
// without this check a member could sit on yesterday's code for days (owner 2026-12-19: a tab opened before #315 still
// showed patron ids in brackets and no member links). Pure so the bare-node golden runs the real code.

/** The commit a stamp's JSON names (the meta tag's `content`, already unescaped), or null when it isn't a 40-hex commit. */
export function commitOfStamp(content: string | null | undefined): string | null {
  if (!content) return null;
  try {
    const stamp = JSON.parse(content) as { commit?: unknown };
    return typeof stamp.commit === "string" && /^[0-9a-f]{40}$/.test(stamp.commit) ? stamp.commit : null;
  } catch {
    return null;
  }
}

/** The 40-hex commit a page's stamp names, read from fetched HTML TEXT, or null when the page has no readable stamp.
 *  Finds the bt-build meta tag first, then reads `content` by name, so attribute order, case and quoting don't matter
 *  (a minifier may reorder them; Gemini #322, gemini_review_patterns #63). The open page itself is read from the DOM. */
export function buildCommitOf(html: string): string | null {
  for (const tag of html.match(/<meta\b[^>]*>/gi) ?? []) {
    const attr = (name: string) => new RegExp(`\\b${name}\\s*=\\s*("([^"]*)"|'([^']*)'|([^\\s>]+))`, "i").exec(tag);
    const n = attr("name");
    if (!n || (n[2] ?? n[3] ?? n[4]) !== "bt-build") continue;
    const c = attr("content");
    const raw = c ? (c[2] ?? c[3] ?? c[4]) : null;
    return commitOfStamp(raw ? raw.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&") : null);
  }
  return null;
}

/** A different release is live. Unknown on either side is never a new release (no reload on a guess). */
export const isNewRelease = (mine: string | null, live: string | null): boolean => !!mine && !!live && mine !== live;
