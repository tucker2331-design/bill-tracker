/**
 * Freshness gate rules (data/refresh_rules.ts): when does an open tab re-read, and which stamp does it hold after?
 * Owner 2026-12-16: "I have to force refresh to see up to date info." The case that produced it: the full read
 * came back as the older cycle, the gate held the new stamp anyway, and the tab sat on old data until the next
 * worker cycle. A real-browser run of the whole page is tools/e2e/live_refresh.mjs.
 *
 * Run:  node web/tools/ts2mjs.mjs web/src/data/refresh_rules.ts /tmp/refresh_rules.mjs \
 *         && node web/src/data/__tests__/refresh.regression.mjs
 */
import { sameStamp, stampMoved, afterFullRead } from "/tmp/refresh_rules.mjs";
let pass = 0, fail = 0;
const is = (n, g, w) => { const ok = JSON.stringify(g) === JSON.stringify(w);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${n}${ok ? "" : `  got ${JSON.stringify(g)} want ${JSON.stringify(w)}`}`); ok ? pass++ : fail++; };

const T6 = "2026-12-16T06:00:00Z", T9 = "2026-12-16T09:00:00Z", T12 = "2026-12-16T12:00:00Z";

// stamps: same instant in another rendering is NOT a change; a blank read never is
is("same instant, other rendering", sameStamp("2026-12-16T06:00:00Z", "2026-12-16T06:00:00.000Z"), true);
is("different instants", sameStamp(T6, T9), false);
is("non-time stamps compare as text", sameStamp("cycle 41", "cycle 41"), true);
is("moved", stampMoved(T9, T6), true);
is("blank poll is unknown, not a change", stampMoved("", T6), false);
is("nothing held yet is not a change", stampMoved(T9, ""), false);
is("rendering difference is not a move", stampMoved("2026-12-16T06:00:00.000Z", T6), false);

// after the full read
is("the announced cycle: hold it, fresh", afterFullRead(T6, T9, T9, 0, 3), { stamp: T9, fresh: true, staleReads: 0, note: "" });
const stale = afterFullRead(T6, T9, T6, 0, 3);
is("an OLDER copy keeps the old stamp (asked again next poll)", [stale.stamp, stale.fresh, stale.staleReads], [T6, false, 1]);
is("... and says so", stale.note.startsWith("freshness gate: the full read is older"), true);
is("then the next poll still sees a move", stampMoved(T9, stale.stamp), true);
const gaveUp = afterFullRead(T6, T9, T6, 3, 3);
is("after the retries it is accepted (no endless re-download)", [gaveUp.stamp, gaveUp.fresh, gaveUp.staleReads], [T9, true, 0]);
is("... and says so", gaveUp.note.includes("after 3 tries"), true);
is("a NEWER copy is held as the stamp (not fetched twice)", afterFullRead(T6, T9, T12, 0, 3).stamp, T12);
is("a non-time stamp is accepted as read", afterFullRead("a", "b", "c", 0, 3), { stamp: "b", fresh: true, staleReads: 0, note: "" });
is("an empty first row is accepted as read", afterFullRead(T6, T9, "", 0, 3).stamp, T9);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
