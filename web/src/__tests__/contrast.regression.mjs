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

const css = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "..", "index.css"), "utf8");
const rootBlock = (css.match(/:root\s*\{([\s\S]*?)\n\}/) || [])[1] || "";
const tokens = Object.fromEntries([...rootBlock.matchAll(/--([a-z0-9-]+)\s*:\s*([^;]+);/g)].map(m => [m[1], m[2].trim()]));

let pass = 0, fail = 0;
const ok = (name, cond, detail) => { console.log(`  ${cond ? "ok  " : "FAIL"} ${name}${detail ? "  " + detail : ""}`); cond ? pass++ : fail++; };

const hex = (name) => { const v = tokens[name]; return /^#[0-9A-Fa-f]{6}$/.test(v || "") ? v : null; };
const lum = (h) => { const [r, g, b] = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255)
  .map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };

// the formula itself, against known values
ok("formula: white on black is 21", Math.abs(ratio("#FFFFFF", "#000000") - 21) < 1e-9);
ok("formula: equal colors are 1", ratio("#777777", "#777777") === 1);

const FLOOR = 4.5;
const check = (texts, bgs) => { for (const t of texts) for (const b of bgs) {
  const ft = hex(t), fb = hex(b);
  if (!ft || !fb) { ok(`--${t} on --${b}`, false, `token missing or not #RRGGBB (${tokens[t]} / ${tokens[b]})`); continue; }
  const r = ratio(ft, fb); ok(`--${t} on --${b}`, r >= FLOOR, r.toFixed(2)); } };

check(["ink", "ink-soft", "ink-faint", "accent", "amber", "red"], ["canvas", "surface", "surface-2"]);
check(["ink"], ["fill", "fill-on"]);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
