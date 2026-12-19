// Every approved design, checked: first the check's own self-tests (it must pass on identical pages and fail on a
// one-letter change, on the approved side and on the site side), then the real comparison. Any surprise fails.
// CI: .github/workflows/design_match.yml (the site builds must exist: web/dist, web/dist-pa, web/dist-ca).
// Exit 0 only if every design is pixel-identical and every self-test behaved.
import { spawnSync } from "node:child_process"; import fs from "node:fs"; import path from "node:path";
import { fileURLToPath } from "node:url";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const DESIGNS = path.join(ROOT, "web", "approved_designs");
const OUT = process.argv[2] || "/tmp/design_match";
const designs = fs.readdirSync(DESIGNS).filter((d) => fs.existsSync(path.join(DESIGNS, d, "manifest.json")));
if (!designs.length) { console.error("no approved designs found"); process.exit(2); }
let bad = 0;
for (const d of designs) {
  const site = JSON.parse(fs.readFileSync(path.join(DESIGNS, d, "site.json"), "utf8"));
  const st = String(site.state || "").toUpperCase();
  if (!st) { console.error(`${d}: site.json names no state`); bad++; continue; }
  const dist = st === "VA" ? "web/dist" : `web/dist-${st.toLowerCase()}`;
  // [label, extra args, the exit code that is correct]
  for (const [label, args, want] of [["self-test: identical pages pass", ["--self-test", "identical"], 0],
                                     ["self-test: one letter changed on the approved page fails", ["--self-test", "one_letter"], 1],
                                     ["self-test: one letter changed in the site's data fails", ["--self-test", "site_one_letter"], 1],
                                     ["the site matches the approved design", [], 0]]) {
    const r = spawnSync(process.execPath, [path.join(ROOT, "tools/design_match/check.mjs"), d, dist, st, path.join(OUT, d, args[1] || "check"), ...args],
      { cwd: ROOT, encoding: "utf8", timeout: 600000 });
    const ok = r.status === want;
    console.log(`${ok ? "OK  " : "FAIL"} ${d}: ${label} (exit ${r.status}, wanted ${want})`);
    if (!ok || !args.length) console.log((r.stdout || "") + (r.stderr || ""));
    if (!ok) bad++;
  }
}
console.log(bad ? `\n${bad} design-match step(s) failed` : "\nall approved designs match");
process.exit(bad ? 1 : 0);
