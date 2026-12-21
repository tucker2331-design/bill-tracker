/**
 * Text contrast floor: every text color token in web/src/index.css :root must clear 4.5:1 (WCAG 2.x AA for small
 * text; Apple HIG gives the same minimum) on every background that text sits on.
 * Measured 2026-12-18 (docs/design/reading_notes.md, Apple HIG section): --ink-faint #727B80 was 3.89 on --surface and
 * 3.49 on --surface-2. Owner approved the fix 2026-12-19 (assumptions_audit #176).
 *
 * Backgrounds: the page and the two card colors. --fill / --fill-on carry only --ink (segmented controls), checked
 * separately below. Fails closed: a token that is missing or not a 6-digit hex is a failure, not a skip.
 *
 * Run:  node web/src/__tests__/contrast.regression.mjs
 */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

// Comments are stripped from the WHOLE file first: a "--x: value;" inside a comment would otherwise be read as a
// token (and the last match wins), and a "}" inside a comment would end the :root block early. (Gemini, PR #311.)
const rootTokens = (text) => {
  const clean = text.replace(/\/\*[\s\S]*?\*\//g, "");
  const block = (clean.match(/:root\s*\{([^}]*)\}/) || [])[1] || "";
  return Object.fromEntries([...block.matchAll(/--([a-z0-9-]+)\s*:\s*([^;]+);/g)].map(m => [m[1], m[2].trim()]));
};
const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "index.css"), "utf8");
const tokens = rootTokens(css);

let pass = 0, fail = 0;
const ok = (name, cond, detail) => { console.log(`  ${cond ? "ok  " : "FAIL"} ${name}${detail ? "  " + detail : ""}`); cond ? pass++ : fail++; };

const hex = (name) => { const v = tokens[name]; return /^#[0-9A-Fa-f]{6}$/.test(v || "") ? v : null; };
const lum = (h) => { const [r, g, b] = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255)
  .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

// the formula itself, against known values
ok("formula: white on black is 21", Math.abs(ratio("#FFFFFF", "#000000") - 21) < 1e-9);
ok("formula: equal colors are 1", ratio("#777777", "#777777") === 1);

// the parser itself: a decoy in a comment never wins, a "}" in a comment does not cut the block, minified works
const decoy = rootTokens(":root {\n  --a: #111111;\n  /* was --a: #999999; } */\n  --b: #222222;\n}");
ok("parser: comment decoy ignored", decoy.a === "#111111", JSON.stringify(decoy));
ok("parser: '}' in a comment does not end :root", decoy.b === "#222222", JSON.stringify(decoy));
ok("parser: minified :root", rootTokens(":root{--a:#111111;--b:#222222}a{color:red}").a === "#111111");
ok("parser: found the real :root (has --canvas)", typeof tokens.canvas === "string");

const FLOOR = 4.5;
const check = (texts, bgs) => { for (const t of texts) for (const b of bgs) {
  const ft = hex(t), fb = hex(b);
  if (!ft || !fb) { ok(`--${t} on --${b}`, false, `token missing or not #RRGGBB (${tokens[t]} / ${tokens[b]})`); continue; }
  const r = ratio(ft, fb); ok(`--${t} on --${b}`, r >= FLOOR, r.toFixed(2)); } };

check(["ink", "ink-soft", "ink-faint", "accent", "amber", "red"], ["canvas", "surface", "surface-2"]);
check(["ink"], ["fill", "fill-on"]);

// Link color means "you can click this" (Apple HIG; Butterick). Text colored --accent is allowed only on selectors that
// are links, buttons or summaries. A new rule that paints plain text in the link color fails here; if the element really
// is clickable, add its selector below. Backgrounds, borders and focus outlines in --accent are not text and are not
// checked. (2026-12-19, assumptions_audit #177.)
const CLICKABLE = new Set(["a", ".sum > summary", ".daycol .evbill", ".cal-bchip.on", ".cal-more", ".cal-link",
  ".fr-link", ".gtoggle", ".ttl-more", ".wb-back", ".lg-bill .lg-bid", ".lg-dirrow .lg-bid",
  "span.lg-name", ".linkish", ".pager button", ".pop-b .done", ".tl-back"]);   // .tl-back: the War Room day timeline's "‹ All bills", a real <button>.   // .pager button: the text pager (audit #11), a real <button>.   // .linkish: the "Try again" button (design audit #9). span.lg-name: a member name inside another link: role=link + click/keyboard handlers (MemberName.tsx)
// @-block headers (@media, @supports, @container) are dropped so their inner rules read as plain rules, and
// pseudo-classes are stripped before the lookup (a:hover is the link a). (Gemini, PR #312.)
const accentText = (text) => [...text.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@[^{};]+\{/g, "")
  .matchAll(/([^{}]+)\{([^}]*)\}/g)]
  .filter(m => /(^|[;\s])color\s*:\s*var\(--accent\)/.test(m[2]))
  .flatMap(m => m[1].split(",").map(s => s.replace(/::?[a-z-]+(\([^)]*\))?/g, "").trim().replace(/\s+/g, " ")));
ok("accent parser: finds text color, skips background/border/comment",
  JSON.stringify(accentText("a{color:var(--accent)} .x{background:var(--accent)} .y{border-color:var(--accent)} /* .z{color:var(--accent)} */"))
  === JSON.stringify(["a"]));
ok("accent parser: a rule inside @media reads with its own selector",
  JSON.stringify(accentText("@media (max-width: 600px) { .x { color: var(--accent) } } a{color:red}")) === JSON.stringify([".x"]));
ok("accent parser: a:hover and .sum > summary:focus-visible read as their base selector",
  JSON.stringify(accentText("a:hover{color:var(--accent)} .sum > summary:focus-visible{color:var(--accent)}"))
  === JSON.stringify(["a", ".sum > summary"]));
const strays = accentText(css).filter(s => !CLICKABLE.has(s));
ok("link color only on clickable text", strays.length === 0, strays.length ? "not clickable: " + strays.join(" | ") : "");

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
