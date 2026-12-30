#!/usr/bin/env node
// Which words on screen does this change add or alter? Reads the site's code with TypeScript's own parser, old and new.
//   node tools/merge_lock/words.mjs origin/main      exit 0 none, 1 some (each is printed)
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { realpathSync, writeFileSync } from "node:fs";
const ts = createRequire(new URL("../../web/package.json", import.meta.url))("typescript");
const git = (...a) => execFileSync("git", a, { encoding: "utf8", maxBuffer: 1 << 28, stdio: ["ignore", "pipe", "ignore"] });
const SHOWN = new Set(["title", "placeholder", "alt", "label", "aria-label"]);
const HIDDEN = new Set(["className", "class", "id", "key", "href", "src", "style", "type", "role", "rel", "target"]);

/** Does this quoted text itself end up on the page: `<p>{"offline"}</p>`, `title={x ? "open" : "shut"}`? */
function shownAt(n, file) {
  let at = n;
  while (ts.isParenthesizedExpression(at.parent) || (ts.isConditionalExpression(at.parent) && at !== at.parent.condition)
         || (ts.isBinaryExpression(at.parent) && ["||", "&&", "??", "+"].includes(at.parent.operatorToken.getText(file)))) at = at.parent;
  if (ts.isJsxExpression(at.parent)) { at = at.parent; if (ts.isJsxElement(at.parent) || ts.isJsxFragment(at.parent)) return true; }
  return ts.isJsxAttribute(at.parent) && SHOWN.has(at.parent.name.getText(file));
}

/** A place no reader sees: one side of a comparison, a `case`, a look-up by name. A word handed to a function counts: it may well show it. */
function inCode(n, file) {
  const p = n.parent;
  return (ts.isBinaryExpression(p) && /^[!=]==?$/.test(p.operatorToken.getText(file))) || ts.isCaseClause(p) || ts.isElementAccessExpression(p)
    || (ts.isPropertyAssignment(p) && p.name === n);
}

const inside = (n, box) => { for (let at = n; at; at = at.parent) if (at === box) return true; return false; };
const nearest = (n, is) => { let at = n.parent; while (at && !is(at)) at = at.parent; return at; };

/** Words only the browser reads: an event's name, a lock's name, the name something is saved under, a page address's setting, how a request is made. Known by where they sit. */
function browserOnly(n, file) {
  const call = nearest(n, (x) => ts.isCallExpression(x) || ts.isFunctionLike(x));
  if (!call || !ts.isCallExpression(call)) return false;
  const f = call.expression.getText(file), [first, second] = call.arguments;
  if (/\.(add|remove)EventListener$/.test(f) || /^localStorage\.(get|set|remove)Item$/.test(f) || f === "navigator.locks.request" || /^new URLSearchParams\(.*\)\.(get|has)$/s.test(f)) return first === n;
  if (!/^(fetch|apiFetch)$/.test(f) || !second || !ts.isObjectLiteralExpression(second)) return false;
  let at = n;                 // only a value written straight into the settings; one that is also kept, or handed on, may be shown
  while (ts.isPropertyAssignment(at.parent) || (ts.isObjectLiteralExpression(at.parent) && at.parent !== second)) at = at.parent;
  return at.parent === second && ["method", "headers", "cache", "mode", "credentials"].includes(at.name?.getText(file));
}

/** Only a value read out: a text, `e`, `e.message`, or a template of those. Anything that runs or keeps something is not. */
const plain = (a) => ts.isStringLiteralLike(a) || ts.isIdentifier(a) || (ts.isPropertyAccessExpression(a) && ts.isIdentifier(a.expression))
  || (ts.isTemplateExpression(a) && a.templateSpans.every((s) => plain(s.expression)));

/** A `try` whose `catch` does nothing with the error but write it to the console. */
function quiet(t) {
  const c = t.catchClause, v = c?.variableDeclaration?.name;
  if (!c || (v && !ts.isIdentifier(v))) return false;
  let ok = true;
  const look = (n) => {
    if (ts.isCallExpression(n) && /^console\.\w+$/.test(n.expression.getText())) { n.arguments.filter((a) => !plain(a)).forEach(look); return; }
    if (v && ts.isIdentifier(n) && n.text === v.text) ok = false;
    ts.forEachChild(n, look);
  };
  look(c.block);
  return ok;
}
const caught = (n) => { const t = nearest(n, (x) => ts.isFunctionLike(x) || (ts.isTryStatement(x) && inside(n, x.tryBlock))); return !!t && ts.isTryStatement(t) && quiet(t); };

/** Can we prove no page ever gets this thrown error? Only when it is caught quietly where it is thrown, or its function is named
 *  nowhere in the site except in calls that are. Anything else counts as shown, since some pages print the error they catch. */
function neverShown(n, all) {
  if (!ts.isThrowStatement(n.parent)) return false;
  if (caught(n.parent)) return true;
  if (nearest(n.parent, (x) => ts.isFunctionLike(x) || (ts.isTryStatement(x) && inside(n, x.tryBlock) && x.catchClause))?.kind === ts.SyntaxKind.TryStatement) return false;
  const f = nearest(n, ts.isFunctionLike);
  if (!f || !ts.isFunctionDeclaration(f) || !f.name || f.asteriskToken || !ts.isSourceFile(f.parent)) return false;
  const later = !!f.modifiers?.some((m) => m.kind === ts.SyntaxKind.AsyncKeyword), name = f.name.text;
  if (f.modifiers?.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)) return false;
  let ok = true, calls = 0;
  const look = (x) => {
    if (!ok) return;
    if ((ts.isIdentifier(x) || ts.isStringLiteralLike(x)) && x.text === name && x !== f.name) {
      const p = x.parent, locks = ts.isCallExpression(p) && p.expression.getText() === "navigator.locks.request" && p.arguments.includes(x);
      if (ts.isImportSpecifier(p) && !p.propertyName) return;
      const call = ts.isCallExpression(p) && (p.expression === x || locks);
      calls++;
      ok = call && (!(later || locks) || ts.isAwaitExpression(p.parent)) && caught(p);
    }
    ts.forEachChild(x, look);
  };
  const seen = f.modifiers?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword) ? all : [f.parent];      // not exported: only its own file can name it
  for (const file of seen) if (file.text.includes(name)) look(file);
  return ok && calls > 0;
}

const parse = (source) => ts.createSourceFile("x.tsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);

/** Every text a page could show: words between tags, and any quoted text with a letter that isn't plainly code. */
export function texts(...sources) {
  const all = sources.map(parse);          // every file of the site at once: whether an error is shown depends on who catches it
  return all.flatMap((file) => textsOf(file, all));
}
function textsOf(file, all) {
  const out = [];
  const put = (s) => { const t = s.replace(/\s+/g, " ").trim(); if (/\p{L}{2}/u.test(t) && !/^\/\S*$/.test(t)) out.push(t); };   // an address like /api/x is never shown
  const visit = (n) => {
    if (ts.isImportDeclaration(n) || ts.isExportDeclaration(n) || ts.isTypeNode(n)) return;
    if (ts.isCallExpression(n) && /^(console\.|new Error|import$|require$)/.test(n.expression.getText(file))) return;
    if (ts.isNewExpression(n) && /Error$/.test(n.expression.getText(file))) { if (!neverShown(n, all)) n.arguments?.forEach(visit); return; }
    if (ts.isJsxAttribute(n) && HIDDEN.has(n.name.getText(file))) return;
    if ((ts.isStringLiteralLike(n) || ts.isTemplateExpression(n)) && browserOnly(n, file)) { ts.forEachChild(n, visit); return; }       // what is worked out inside it still counts
    if (ts.isJsxText(n)) put(n.text);
    else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) {
      const own = shownAt(n, file);
      const word = /^[\p{L}'’-]+[.…!?]?$/u.test(n.text) && !/\p{Ll}\p{Lu}/u.test(n.text);          // one plain word, not aCodeName or a_code_name
      if (own || /\s/.test(n.text.trim()) || (word && (!inCode(n, file) || /^\p{Lu}\p{Ll}/u.test(n.text)))) put(n.text);
    } else if (ts.isTemplateExpression(n)) put([n.head.text, ...n.templateSpans.map((s) => "{}" + s.literal.text)].join(""));
    ts.forEachChild(n, visit);
  };
  visit(file);
  return out;
}
export function added(before, after) {
  const left = new Map();
  for (const t of before) left.set(t, (left.get(t) ?? 0) + 1);
  return after.filter((t) => { const n = left.get(t) ?? 0; if (n) left.set(t, n - 1); return !n; });
}
if (process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const base = git("merge-base", process.argv[2], "HEAD").trim();
  const code = (p) => /\.tsx?$/.test(p) && !p.includes("__tests__");
  // the whole site on both sides, so a sentence that only moved is not new, and an old error a page starts to print is
  const site = (at) => texts(...git("ls-tree", "-r", "--name-only", at, "--", "web/src").split("\n").filter(code).map((p) => git("show", `${at}:${p}`)));
  const paths = git("diff", "--name-only", "--no-renames", base, "HEAD", "--", "web/src").split("\n").filter(code);
  const now = paths.length ? site("HEAD") : [], was = paths.length ? site(base) : [];
  const fresh = [...new Set(added(was, now))];
  for (const t of fresh) console.log(`new on screen: ${t}`);
  if (fresh.length) console.log("Counted but never seen? Write a code_like_this, and send what only we read to the console instead of throwing it.");
  console.log(fresh.length ? `${fresh.length} new or changed text(s) in ${paths.length} file(s)` : `No new words in ${paths.length} changed site file(s)`);
  const at = process.argv.indexOf("--count");
  if (at > 0) writeFileSync(process.argv[at + 1], String(fresh.length));      // the count, and exit 0: any other end means it broke
  else process.exit(fresh.length ? 1 : 0);
}
