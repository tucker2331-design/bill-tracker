// The approved-page port must FAIL LOUDLY, never adapt quietly: a changed approved file, a lift that no longer
// matches, or a data line that went missing each stop the build (tools/design_match/approved_port.mjs).
import fs from "node:fs"; import os from "node:os"; import path from "node:path"; import { fileURLToPath } from "node:url";
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const { loadApproved, moduleSource } = await import("./approved_port.mjs");
const SRC = path.join(ROOT, "web/approved_designs/legislator_page");
let pass = 0, fail = 0;
const t = (name, fn) => { try { fn(); console.log("  ok   " + name); pass++; } catch (e) { console.log("  FAIL " + name + ": " + e.message); fail++; } };
const copy = (mut) => { const d = fs.mkdtempSync(path.join(os.tmpdir(), "port-")); for (const f of fs.readdirSync(SRC)) fs.copyFileSync(path.join(SRC, f), path.join(d, f)); mut(d); return d; };
const throws = (d, re) => { try { loadApproved(d); } catch (e) { if (re.test(e.message)) return; throw new Error("wrong error: " + e.message); } throw new Error("did not fail"); };

t("the approved design loads and its fixture holds the demo's data", () => {
  const a = loadApproved(SRC);
  if (a.fixture.DATA.member.name !== "Lisa Borowski") throw new Error("fixture member " + a.fixture.DATA.member.name);
  if (!moduleSource(a).includes("export function run(document, window, __page, __site)")) throw new Error("module shape");
});
t("one changed byte in the approved file fails (sha256)", () => throws(copy((d) => {
  const f = path.join(d, "v6.html"); fs.writeFileSync(f, fs.readFileSync(f, "utf8").replace(">Shade by<", ">Shade bv<"));
}), /changed: sha256/));
t("a lift whose text is no longer in the approved file fails", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8")); p.lifts[3].find = "§" + p.lifts[3].find; fs.writeFileSync(f, JSON.stringify(p));
}), /expected 1 of/));
t("a data line the port expects but the file lacks fails", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8")); p.data.push("NOT_THERE"); fs.writeFileSync(f, JSON.stringify(p));
}), /NOT_THERE/));
console.log(`\n${pass} passed, ${fail} failed`); process.exit(fail ? 1 : 0);
