// The approved page, taken apart so the SITE can run it: its styles, its markup and its script, byte for byte from the
// approved file (web/approved_designs/<design>/), with only the changes listed in that folder's port.json.
//
// Why the site runs the approved file instead of a rebuild of it (owner, 2026-12-19: "i want exactly how we designed
// it, not close enough"): a rebuild is a redraw, and a redraw drifts. Here the site build (web/vite.config.ts) and the
// design check (tools/design_match/check.mjs) both read the SAME approved file through this module, so the page the
// site serves cannot quietly differ from the page that was approved. The only differences are the ones written down:
//   - port.json "lifts": a member- or state-specific word in the demo (a county name, a link) becomes a value from
//     the member's data file. Each lift names the exact text it replaces and how many times it must appear; if the
//     approved file changes so that a lift no longer matches, the build FAILS (nothing is silently skipped).
//   - manifest.json "amendments": a later site-wide change the owner approved after this demo (e.g. a colour token),
//     applied to BOTH sides of the check, and listed so it is never hidden.
// The fixture (the demo's own data with every lifted value set to the demo's own text) rebuilds the demo exactly; the
// design check feeds it to the site and requires zero differing pixels.
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";

const fail = (msg) => { throw new Error(`approved design port: ${msg}`); };

/** Replace `find` with `to` in `text`, requiring exactly `count` occurrences. */
function liftOnce(text, { find, to, count = 1 }, where) {
  const n = text.split(find).length - 1;
  if (n !== count) fail(`${where}: expected ${count} of ${JSON.stringify(find.slice(0, 80))}, found ${n}`);
  return text.split(find).join(to);
}

/** The page's inline scripts (`<script>` with no attributes), in page order, as regex matches (index = position). */
const inlineScripts = (html) => [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];

/** Read and take apart one approved design. Throws (fails the build) on any mismatch. */
export function loadApproved(designDir) {
  const manifest = JSON.parse(fs.readFileSync(path.join(designDir, "manifest.json"), "utf8"));
  const raw = fs.readFileSync(path.join(designDir, manifest.approved));
  const sha = createHash("sha256").update(raw).digest("hex");
  if (sha !== manifest.sha256) fail(`${manifest.approved} changed: sha256 ${sha} != manifest ${manifest.sha256}`);
  const port = JSON.parse(fs.readFileSync(path.join(designDir, "port.json"), "utf8"));
  const html = raw.toString("utf8");

  // styles: every <style> block, in order
  const css = [...html.matchAll(/<style>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join("\n");
  // markup: from the page's <main> through the last element before the script (the tooltip and the dialogs)
  const mStart = html.indexOf(port.markup.from), mEnd = html.indexOf(port.markup.until);
  if (mStart < 0 || mEnd < 0 || mEnd < mStart) fail(`markup bounds not found (${port.markup.from} .. ${port.markup.until})`);
  let markup = html.slice(mStart, mEnd);
  // script: the inline <script>s, in page order, run as one (v9 ends with a second, small one that moves a row);
  // their data lines become the member's data file (see `data` below)
  const scripts = inlineScripts(html);
  if (!scripts.length) fail("no inline <script>");
  const lines = scripts.map((m) => m[1]).join("\n").split("\n");
  const fixture = {};
  const kept = [];
  for (const line of lines) {
    const d = port.data.find((name) => line.startsWith(`const ${name} = `));
    if (!d) { kept.push(line); continue; }
    if (d in fixture) fail(`data line ${d} appears twice`);
    // the literal after `const NAME = ` up to the closing `;` (and any trailing comment) is plain JSON or a JS object
    const body = line.slice(`const ${d} = `.length).replace(/;\s*(\/\/.*)?$/, "");
    fixture[d] = Function(`"use strict"; return (${body});`)();
  }
  for (const d of port.data) if (!(d in fixture)) fail(`data line const ${d} = ... not found`);
  let script = kept.join("\n");

  // lifts: the demo's member- and state-specific words become values from the member's data file (P.<key>)
  // markup lifts become {{key}} slots filled from the data file's `text`; the fixture's `text` is the demo's own words
  const text = {};
  for (const l of port.lifts) {
    if (l.in === "markup") { markup = liftOnce(markup, { ...l, to: `{{${l.key}}}` }, `markup lift ${l.key}`); text[l.key] = l.find; }
    else if (l.in === "script") script = liftOnce(script, l, `script lift ${l.key}`);
    else fail(`lift ${l.key}: "in" must be markup or script`);
  }
  // words: the demo's own state/chamber words. Script lifts read them as __page.words.<key>; the fixture carries the
  // demo's values, so the check rebuilds the demo exactly. Every word a lift reads must be declared, and every declared
  // word must be read (an unused or undeclared word fails the build, like a lift that stops matching).
  const words = port.words || {};
  const read = new Set([...script.matchAll(/__page\.words\.([A-Za-z_]+)/g)].map((m) => m[1]));
  const declared = (k) => Object.prototype.hasOwnProperty.call(words, k);   // not `in`: toString is "in" every object
  for (const k of read) if (!declared(k)) fail(`a lift reads __page.words.${k}, which port.json "words" does not declare`);
  for (const k of Object.keys(words)) if (!read.has(k)) fail(`port.json word "${k}" is read by no lift`);
  // amendments: later owner-approved site-wide changes, appended last so they win (listed in manifest.json)
  const amend = (manifest.amendments || []).map((a) => a.css).join("\n");
  return { manifest, port, css, markup, script, fixture: { ...fixture, text, words: { ...words } }, amendCss: amend };
}

/**
 * The page's styles for a shadow root. The demo styles a whole document (html > body > main); inside a shadow root
 * the same two levels exist as the host element and one wrapper: `:root` -> `:host`, `body` -> `.approved-body`
 * (BODY_CLASS). Keeping them separate keeps the cascade the same (the demo's body sets its own font, which must win
 * over the :root font exactly as it does in the approved file). Nothing else in the CSS is touched.
 */
export const BODY_CLASS = "approved-body";
export function shadowCss(a) {
  const map = (s) => s.replace(/(^|[\s,}])(:root|body)(?=[\s,{:.])/g, (m, pre, sel) => pre + (sel === ":root" ? ":host" : "." + BODY_CLASS));
  // `all: initial` first: the approved page's <html> inherits nothing, so neither may the host (the site's own body
  // styles, e.g. its letter-spacing, would otherwise flow into the page)
  return ":host { all: initial; }\n" + map(a.css) + "\n:host { display: block; }\n" + map(a.amendCss);
}

/** Source of the virtual module the site imports (web/vite.config.ts). */
export function moduleSource(a) {
  const names = a.port.data.map((d) => `${d} = __page.${d}`).join(", ");
  return [
    `export const CSS = ${JSON.stringify(shadowCss(a))};`,
    `export const MARKUP = ${JSON.stringify(`<div class="${BODY_CLASS}">` + a.markup + "</div>")};`,
    `export const LIFT_KEYS = ${JSON.stringify(a.port.lifts.filter((l) => l.in === "markup").map((l) => l.key))};`,
    `export const WORD_KEYS = ${JSON.stringify(Object.keys(a.port.words || {}))};`,
    // the demo's script, verbatim apart from the lifts, run against the page's shadow root (`document`) and a
    // window whose listeners are removed when the page closes (`window`); __page = the member data file, __site = site hooks
    `export function run(document, window, __page, __site) {`,
    `  const ${names};`,
    a.script,
    `}`,
  ].join("\n");
}

/**
 * The approved page as the check renders it: its amendments applied, and its script run after the browser's first
 * frame instead of during page load. Why the second: the site is an app, so it can only draw this page after its
 * first frame, and Chromium places a sub-pixel hairline (the section bar's .5px rule, at a fractional y) one row
 * differently depending on whether it was drawn before or after the first frame. Measured 2026-12-19: the approved
 * file itself, drawn after its first frame, matches the site pixel for pixel (and differs from itself drawn during
 * load by that one row). Drawing both sides the same way compares the design, not the moment it was drawn; the
 * tolerance stays zero.
 */
export function amendedApprovedHtml(a, raw) {
  let html = raw;
  if (a.amendCss) {
    const i = html.lastIndexOf("</style>");
    html = html.slice(0, i) + "\n/* amendments (manifest.json) */\n" + a.amendCss + "\n" + html.slice(i);
  }
  // every inline script, in order, deferred together (as the site runs them: one function, after the first frame)
  const scripts = inlineScripts(html);
  if (!scripts.length) fail("approved page has no inline script to defer");
  const body = scripts.map((m) => m[1]).join("\n");
  for (const m of [...scripts].reverse().slice(0, -1)) html = html.slice(0, m.index) + html.slice(m.index + m[0].length);
  const k = scripts[0].index, e = k + scripts[0][0].length;
  // "after the first frame" = after the browser reports its own first paint (not a guessed frame count: a guess was
  // early enough on one machine and too early on CI's), then one more task, as the site's data fetch would be
  const wait = "new Promise((ok) => { const done = () => setTimeout(ok, 50);"
    + " if (performance.getEntriesByName('first-paint').length) return done();"
    + " new PerformanceObserver((l, o) => { if (l.getEntriesByName('first-paint').length) { o.disconnect(); done(); } }).observe({ type: 'paint', buffered: true }); })";
  return html.slice(0, k) + "<script>" + wait + ".then(() => {\n" + body + "\n});</script>" + html.slice(e);
}
