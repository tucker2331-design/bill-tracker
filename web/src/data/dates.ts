// Robust LIS date parsing. Date.parse is unreliable here (CodeRabbit/Gemini/Qodo #165): it is
// format/locale-dependent for `M/D/YYYY`, and it treats `YYYY-MM-DD` as UTC midnight — which shifts the
// displayed calendar day by one in western timezones. Parse explicitly into a LOCAL date instead.
export function parseLisDate(raw: string | undefined | null): Date | null {
  const s = String(raw ?? "").trim();
  let y: number, mo: number, d: number;
  let m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(s);
  if (m) { y = +m[1]; mo = +m[2]; d = +m[3]; }
  else {
    m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(s);
    if (!m) return null;
    mo = +m[1]; d = +m[2]; y = +m[3];
  }
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;          // reject out-of-range parts
  const dt = new Date(y, mo - 1, d);
  // reject JS rollover (e.g. Feb 31 → Mar 3): the constructed date must echo the parts back
  if (dt.getFullYear() !== y || dt.getMonth() !== mo - 1 || dt.getDate() !== d) return null;
  return dt;
}

// Local calendar-day key, for same-day comparison.
export function dayKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** The day to show when paging `weeks` from `day`'s week, or null when that whole week (Sunday to Saturday) lies outside the days that
 *  hold meetings. The same weekday, moved inside those days: comparing the weekday itself hid a week whose only meetings fall earlier
 *  or later in it (on a Friday, next Monday's hearings could not be paged to). */
export function pageWeek(day: string, weeks: number, minKey: string, maxKey: string): string | null {
  const d = parseLisDate(day);
  if (!d || !minKey || !maxKey) return null;
  const at = (n: number) => dayKey(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n));
  const same = at(weeks * 7), sunday = at(weeks * 7 - d.getDay()), saturday = at(weeks * 7 - d.getDay() + 6);
  if (saturday < minKey || sunday > maxKey) return null;
  return same < minKey ? minKey : same > maxKey ? maxKey : same;
}

// Sort key (ms) for a LIS date string; 0 (oldest) when unparseable.
export function dateSort(raw: string): number {
  const d = parseLisDate(raw);
  return d ? d.getTime() : 0;
}

/** Calendar keys for an instant use the legislature's clock, never the viewer's timezone. */
export function legislativeDay(instant: Date, timezone: string): string {
  if (!Number.isFinite(instant.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-US", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" })
    .formatToParts(instant);
  const part = (type: string) => parts.find(p => p.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** The instant a legislature's clock reads this day and minute ("2027-01-14", 9:30 AM), wherever the viewer is. */
export function legislativeInstant(day: string, minutes: number, timezone: string): Date | null {
  const d = parseLisDate(day);
  if (!d) return null;
  const wall = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), 0, minutes);
  const f = new Intl.DateTimeFormat("en-US", { timeZone: timezone, hourCycle: "h23", year: "numeric", month: "numeric",
    day: "numeric", hour: "numeric", minute: "numeric" });
  const ahead = (t: number) => {   // how far that clock is ahead of UTC at instant t
    const p = Object.fromEntries(f.formatToParts(new Date(t)).map((x) => [x.type, Number(x.value)]));
    return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) - t;
  };
  return new Date(wall - ahead(wall - ahead(wall)));
}

/** Owner-approved date vocabulary (#7): full date, weekday date, elapsed age.
 * Source date-only values stay calendar dates; explicit-offset timestamps are instants. */
export function formatDate(value: string | Date | null | undefined, form: "date" | "weekday" | "relative",
  timezone: string, now = Date.now()): string {
  if (value === null || value === undefined || value === "") return "";
  let date: Date | null;
  const instant = value instanceof Date || /T.*(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  if (value instanceof Date) date = value;
  else if (instant) date = parseLisDate(value) ? new Date(value) : null;
  else {
    const calendar = parseLisDate(value);
    date = calendar ? new Date(Date.UTC(calendar.getFullYear(), calendar.getMonth(), calendar.getDate())) : null;
  }
  if (!date || !Number.isFinite(date.getTime())) return "";
  if (form === "relative") {
    const ms = now - date.getTime(), age = Math.abs(ms);
    if (age < 60_000) return "just now";
    const [n, unit] = age < 3_600_000 ? [Math.max(1, Math.round(age / 60_000)), "min"]
      : age < 172_800_000 ? [Math.round(age / 3_600_000), "hr"] : [Math.round(age / 86_400_000), "days"];
    return ms < 0 ? `in ${n} ${unit}` : `${n} ${unit} ago`;
  }
  const options: Intl.DateTimeFormatOptions = { timeZone: instant ? timezone : "UTC", month: "short", day: "numeric" };
  if (form === "date") options.year = "numeric";
  else options.weekday = "short";
  return new Intl.DateTimeFormat("en-US", options).format(date);
}
