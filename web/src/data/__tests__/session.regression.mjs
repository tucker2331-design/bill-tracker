import assert from 'node:assert/strict';
import { sourceSessionCode } from '/tmp/session_rules.mjs';
for (const code of ['20271', '2025_0', '2023_1', '20252026', '2025']) assert.equal(sourceSessionCode(code, '20261'), code);
assert.equal(sourceSessionCode('', '20261'), '20261');
assert.throws(() => sourceSessionCode('', null), /missing/);
assert.throws(() => sourceSessionCode('2025\u0000_0', null), /invalid/);
console.log('8 native session identity regressions passed');
