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
  const f = path.join(d, JSON.parse(fs.readFileSync(path.join(d, "manifest.json"), "utf8")).approved);   // whichever file is approved now
  fs.writeFileSync(f, fs.readFileSync(f, "utf8").replace(">Shade by<", ">Shade bv<"));
}), /changed: sha256/));
t("a lift whose text is no longer in the approved file fails", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8")); p.lifts[3].find = "§" + p.lifts[3].find; fs.writeFileSync(f, JSON.stringify(p));
}), /expected 1 of/));
t("a data line the port expects but the file lacks fails", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8")); p.data.push("NOT_THERE"); fs.writeFileSync(f, JSON.stringify(p));
}), /NOT_THERE/));
t("a lift reading a word the port does not declare fails", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8")); delete p.words.chamber; fs.writeFileSync(f, JSON.stringify(p));
}), /__page\.words\.chamber/));
t("a lift reading an inherited name (toString) is not a declared word", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8"));
  const l = p.lifts.find((x) => x.in === "script" && /__page\.words\.chamber/.test(x.to));
  l.to = l.to.replace("__page.words.chamber", "__page.words.toString"); fs.writeFileSync(f, JSON.stringify(p));
}), /__page\.words\.toString/));
t("a declared word no lift reads fails", () => throws(copy((d) => {
  const f = path.join(d, "port.json"); const p = JSON.parse(fs.readFileSync(f, "utf8")); p.words.unused_word = "x"; fs.writeFileSync(f, JSON.stringify(p));
}), /unused_word/));
t("the fixture carries the demo's words, and the module names them", () => {
  const a = loadApproved(SRC);
  if (a.fixture.words.state !== "Pennsylvania") throw new Error("fixture words.state " + a.fixture.words.state);
  if (!moduleSource(a).includes("export const WORD_KEYS")) throw new Error("no WORD_KEYS export");
});
console.log(`\n${pass} passed, ${fail} failed`); process.exit(fail ? 1 : 0);
