import assert from 'node:assert/strict';
import { formatDate, legislativeDay, legislativeInstant, pageWeek } from '/tmp/dates.mjs';
const east = 'America/New_York', west = 'America/Los_Angeles';
const instant = new Date('2027-01-01T05:30:00Z');
assert.equal(legislativeDay(instant, east), '2027-01-01');
assert.equal(legislativeDay(instant, west), '2026-12-31');
assert.equal(formatDate('11/17/2026', 'date', west), 'Nov 17, 2026');
assert.equal(formatDate('2026-12-20', 'weekday', east), 'Sun, Dec 20');
assert.equal(formatDate('2026-12-20', 'date', 'Asia/Tokyo'), 'Dec 20, 2026');
assert.equal(formatDate(instant, 'date', west), 'Dec 31, 2026');
assert.equal(formatDate('2027-01-01T05:30:00Z', 'date', west), 'Dec 31, 2026');
assert.equal(formatDate('2026-02-31', 'date', east), '');
assert.equal(formatDate('2026-02-31T12:00:00Z', 'date', east), '');
assert.equal(formatDate(new Date('invalid'), 'date', east), '');
assert.equal(formatDate(null, 'relative', east), '');
assert.equal(formatDate(new Date(0), 'relative', east, 16 * 3600000), '16 hr ago');
assert.equal(formatDate(new Date(0), 'relative', east, 30 * 60000), '30 min ago');
assert.equal(formatDate(new Date(0), 'relative', east, 2 * 86400000), '2 days ago');
assert.equal(formatDate(new Date(120000), 'relative', east, 0), 'in 2 min');
assert.equal(formatDate(new Date(0), 'relative', east, 1000), 'just now');
// DST changes the offset, never the legislative calendar's date-only interpretation.
assert.equal(legislativeDay(new Date('2026-03-08T07:01:00Z'), east), '2026-03-08');
// A meeting's clock is the legislature's wherever the viewer is (CI runs this file under Honolulu and Tokyo clocks).
assert.equal(legislativeInstant('2027-01-14', 9 * 60 + 30, east).toISOString(), '2027-01-14T14:30:00.000Z');
assert.equal(legislativeInstant('2027-01-14', 9 * 60 + 30, west).toISOString(), '2027-01-14T17:30:00.000Z');
assert.equal(legislativeInstant('2027-03-14', 9 * 60, east).toISOString(), '2027-03-14T13:00:00.000Z');  // clocks moved that morning
assert.equal(legislativeInstant('2027-03-13', 23 * 60, east).toISOString(), '2027-03-14T04:00:00.000Z');  // and not yet the night before
assert.equal(legislativeInstant('2027-02-31', 60, east), null);
// Paging weeks: a week with a meeting anywhere in it can be reached; one wholly outside the days that hold meetings can't.
// Friday Jan 15, the last meeting on Tuesday Jan 19, the first on Wednesday Jan 6.
assert.equal(pageWeek('2027-01-15', 1, '2027-01-06', '2027-01-19'), '2027-01-19');
assert.equal(pageWeek('2027-01-11', -1, '2027-01-06', '2027-01-19'), '2027-01-06');
assert.equal(pageWeek('2027-01-13', -1, '2027-01-06', '2027-01-19'), '2027-01-06');
assert.equal(pageWeek('2027-01-19', 1, '2027-01-06', '2027-01-19'), null);
assert.equal(pageWeek('2027-01-06', -1, '2027-01-06', '2027-01-19'), null);
assert.equal(pageWeek('2027-03-10', 1, '2027-01-06', '2027-04-19'), '2027-03-17');   // across the clock change
assert.equal(pageWeek('2027-01-15', 1, '', ''), null);
console.log('29 date/legislative-clock regressions passed');
