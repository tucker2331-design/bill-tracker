/**
 * Open tabs pick up a new release — the stamp reader and the compare (data/release_rules.ts).
 * Run:  node web/tools/ts2mjs.mjs web/src/data/release_rules.ts /tmp/release_rules.mjs \
 *         && node web/src/data/__tests__/release.regression.mjs
 */
import { buildCommitOf, commitOfStamp, isNewRelease } from "/tmp/release_rules.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

const A = "6cf879016318cf5b7512956218680a6887be388c", B = "0ed1df1e6a5f3fea32a3a1f6fa3932f8c7d99b84";
// exactly what Vite writes (the live VA page, 2026-12-19)
const page = (c) => `<head><meta name="bt-build" content="{&quot;state&quot;:&quot;VA&quot;,&quot;commit&quot;:&quot;${c}&quot;,&quot;built&quot;:&quot;2026-12-19T18:24:51Z&quot;}"></head>`;
is("reads the commit from the live page's stamp", buildCommitOf(page(A)), A);
is("no stamp -> null", buildCommitOf("<head></head>"), null);
is("a build outside git ('unknown') -> null", buildCommitOf(page("unknown")), null);
is("unreadable stamp -> null", buildCommitOf('<meta name="bt-build" content="{not json">'), null);
// a minifier or formatter may reorder attributes or change case and quoting (Gemini #322, gemini_review_patterns #63)
const json = (c) => `{&quot;state&quot;:&quot;VA&quot;,&quot;commit&quot;:&quot;${c}&quot;}`;
is("content before name", buildCommitOf(`<meta content="${json(A)}" name="bt-build">`), A);
is("upper-case tag and attributes", buildCommitOf(`<META NAME="bt-build" CONTENT="${json(A)}">`), A);
is("single-quoted attributes", buildCommitOf(`<meta name='bt-build' content='{"commit":"${A}"}'>`), A);
is("another meta first is skipped", buildCommitOf(`<meta name="viewport" content="x"><meta name="bt-build" content="${json(A)}">`), A);
is("a name that only contains bt-build is not it", buildCommitOf(`<meta name="not-bt-build" content="${json(A)}">`), null);
is("the open page's own stamp (DOM content, already unescaped)", commitOfStamp(`{"state":"VA","commit":"${A}"}`), A);
is("no DOM stamp -> null", commitOfStamp(undefined), null);
is("same release -> stay", isNewRelease(A, A), false);
is("different release -> load it", isNewRelease(A, B), true);
is("unknown on either side never reloads", [isNewRelease(null, B), isNewRelease(A, null)], [false, false]);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
