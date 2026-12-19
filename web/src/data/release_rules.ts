// Which release a page is running. Every build stamps its index.html with <meta name="bt-build"> (vite.config.ts
// buildStamp; the site probe reads the same stamp). A tab left open keeps running the JavaScript it loaded, so
// without this check a member could sit on yesterday's code for days (owner 2026-12-19: a tab opened before #315 still
// showed patron ids in brackets and no member links). Pure so the bare-node golden runs the real code.

/** The 40-hex commit a page's stamp names, or null when the page has no readable stamp. */
export function buildCommitOf(html: string): string | null {
  const m = /<meta\s+name="bt-build"\s+content="([^"]*)"/.exec(html);
  if (!m) return null;
  try {
    const stamp = JSON.parse(m[1].replace(/&quot;/g, '"').replace(/&amp;/g, "&")) as { commit?: unknown };
    return typeof stamp.commit === "string" && /^[0-9a-f]{40}$/.test(stamp.commit) ? stamp.commit : null;
  } catch {
    return null;
  }
}

/** A different release is live. Unknown on either side is never a new release (no reload on a guess). */
export const isNewRelease = (mine: string | null, live: string | null): boolean => !!mine && !!live && mine !== live;
