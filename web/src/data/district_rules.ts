// The District section of the legislator page: reading one chamber's census file (web/districts/<st>/<chamber>.json,
// written by tools/districts/export_web.py) and the few rules the page applies to it. Pure and dependency-free so the
// bare-node golden (data/__tests__/district.regression.mjs) runs the real code.
//
// A member is matched to a census district by chamber and district NUMBER (leading zeros dropped on both sides:
// the census writes "072", the Legislators tab "72"), never by name.

export interface Measure { k: string; label: string; of: string }
/** [count, of (the denominator), census margin of error (90%), 1 = rough estimate: coefficient of variation over 30%,
 *  i.e. margin / 1.645 / count > 0.30 (tools/districts/build_profiles.py measure_block)] */
export type Cell = [number, number, number, number];
export interface DistrictRow {
  people: number;
  median_income: { value: number | null; moe: number };
  m: Record<string, Cell>;
  places: { schools: number; nursing_homes: number; nursing_home_beds: number; hospitals: number };
  counties: [string, boolean][];      // [name, wholly inside the district]
  schools: [string, boolean][];       // school districts, same shape
  overlap: [string, number][];        // [other chamber's district, residents in common], largest first
}
export interface DistrictFile {
  v: number;
  state: string;
  chamber: "lower" | "upper";
  source: string;
  measures: Measure[];
  statewide: { people: number; median_income: { value: number | null; moe: number }; m: Record<string, [number, number]> };
  hospitals_not_placed: number;
  map: { w: number; h: number; paths: Record<string, string> };
  districts: Record<string, DistrictRow>;
}
export type DistrictLoad =
  | { status: "ok"; file: DistrictFile }
  | { status: "unavailable"; reason: "no_file" | "bad_file" };

export const FILE_VERSION = 1;

/** The site's contract chamber names to the census's. */
export const chamberFile = (chamber: string): "lower" | "upper" | null =>
  chamber === "House" ? "lower" : chamber === "Senate" ? "upper" : null;

/** Check the parts the page reads; anything else is "bad_file", never a half-drawn section. */
export function parseDistrictFile(x: unknown, chamber: "lower" | "upper"): DistrictLoad {
  const f = x as DistrictFile;
  const ok = !!f && typeof f === "object" && f.v === FILE_VERSION && f.chamber === chamber
    && Array.isArray(f.measures) && f.measures.length > 0
    && !!f.statewide && typeof f.statewide.people === "number" && !!f.statewide.m
    && !!f.map && typeof f.map.w === "number" && typeof f.map.h === "number" && !!f.map.paths
    && !!f.districts && typeof f.districts === "object" && Object.keys(f.districts).length > 0
    && f.measures.every((m) => Array.isArray(f.statewide.m[m.k]));
  return ok ? { status: "ok", file: f } : { status: "unavailable", reason: "bad_file" };
}

/** "072" and "72" are the same district; a district that is not a number (some states name them) compares as written. */
export const districtKey = (d: string): string => {
  const t = (d ?? "").trim();
  return /^\d+$/.test(t) ? String(Number(t)) : t.toUpperCase();
};

/** The census code and row for a member's district number, or null when the file has no such district. */
export function findDistrict(file: DistrictFile, district: string): [string, DistrictRow] | null {
  const want = districtKey(district);
  if (!want) return null;
  for (const [code, row] of Object.entries(file.districts)) if (districtKey(code) === want) return [code, row];
  return null;
}

export interface Gap {
  k: string; label: string; of: string;
  count: number; share: number | null; state: number | null; rough: boolean;
  /** How far the district is from the state, as a ratio either way (2 = twice or half the state's share). */
  far: number;
}

const share = (count: number, of: number): number | null => (of > 0 ? count / of : null);

/** Farthest first, then the file's order. Equal first, written out: two infinite distances subtract to NaN, which the
 *  old `(b - a) || tiebreak` survived only because NaN is falsy (Gemini #320 flagged it). Always a finite number. */
export const byDistance = (fa: number, ia: number, fb: number, ib: number): number =>
  fa === fb ? ia - ib : fb > fa ? 1 : -1;

/** Every measure, the district's share beside the state's, farthest from the state first (the v6 design's
 *  "Biggest differences"). A share of 0 where the state has some is the farthest of all; a measure the state has
 *  none of is not a difference and goes last. Ties keep the file's order. */
export function gaps(file: DistrictFile, row: DistrictRow): Gap[] {
  const out = file.measures.map((m, i) => {
    const [count, of, , rough] = row.m[m.k] ?? [0, 0, 0, 0];
    const [sc, so] = file.statewide.m[m.k];
    const s = share(count, of), st = share(sc, so);
    let far = 0;
    if (s != null && st != null && st > 0) far = s === 0 ? Infinity : Math.max(s / st, st / s);
    return { g: { k: m.k, label: m.label, of: m.of, count, share: s, state: st, rough: rough === 1, far }, i };
  });
  out.sort((a, b) => byDistance(a.g.far, a.i, b.g.far, b.i));
  return out.map((x) => x.g);
}

export interface Box { x0: number; y0: number; x1: number; y1: number }

/** The bounding box of an SVG path made of M/L/Z commands with "x,y" pairs (the export's only form). */
export function pathBox(d: string): Box | null {
  const nums = d.match(/-?\d+(?:\.\d+)?/g);
  if (!nums || nums.length < 2) return null;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i + 1 < nums.length; i += 2) {
    const x = Number(nums[i]), y = Number(nums[i + 1]);
    if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  return { x0, y0, x1, y1 };
}

/** The view around a district: its box plus a margin on every side, at least `minFrac` of the state's width across
 *  (a city district is a speck otherwise), with the map's own aspect so nothing is stretched, kept inside the state. */
export function viewAround(b: Box, w: number, h: number, margin = 0.6, minFrac = 0.08): Box {
  const aspect = h / w;
  let vw = Math.max((b.x1 - b.x0) * (1 + 2 * margin), w * minFrac);
  let vh = Math.max((b.y1 - b.y0) * (1 + 2 * margin), vw * aspect * 0.6);
  vw = Math.max(vw, vh / (aspect * 1.4));
  vw = Math.min(vw, w); vh = Math.min(vh, h);
  const cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2;
  const x0 = Math.min(Math.max(cx - vw / 2, 0), w - vw), y0 = Math.min(Math.max(cy - vh / 2, 0), h - vh);
  return { x0, y0, x1: x0 + vw, y1: y0 + vh };
}

export const overlaps = (a: Box, b: Box): boolean => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

const ringsOf = (d: string): number[][] =>
  d.split("M").filter(Boolean).map((r) => (r.match(/-?\d+(?:\.\d+)?/g) ?? []).map(Number)).filter((n) => n.length >= 6);

/** Inside the shape by the even-odd rule over every ring (holes and islands included), as the map fills it. */
export function inside(x: number, y: number, rings: number[][]): boolean {
  let c = false;
  for (const n of rings) {
    for (let i = 0, j = n.length - 2; i < n.length; j = i, i += 2) {
      const xi = n[i], yi = n[i + 1], xj = n[j], yj = n[j + 1];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
    }
  }
  return c;
}

/** Where a district's number is drawn: the area centroid of its largest ring when that point is inside the shape;
 *  otherwise (a ring around a hole, a crescent) the middle of the widest inside stretch on the horizontal line through
 *  it. VA HD 55 is the case: its outer ring's centroid falls in the HD 54 enclave. */
export function centroid(d: string): [number, number] | null {
  const rings = ringsOf(d);
  let best: [number, number, number] | null = null;      // [cx, cy, |area|]
  for (const n of rings) {
    let a = 0, cx = 0, cy = 0;
    for (let i = 0; i < n.length; i += 2) {
      const x0 = n[i], y0 = n[i + 1], x1 = n[(i + 2) % n.length], y1 = n[(i + 3) % n.length];
      const c = x0 * y1 - x1 * y0;
      a += c; cx += (x0 + x1) * c; cy += (y0 + y1) * c;
    }
    const pt: [number, number, number] = a ? [cx / (3 * a), cy / (3 * a), Math.abs(a / 2)] : [n[0], n[1], 0];
    if (!best || pt[2] > best[2]) best = pt;
  }
  if (!best) return null;
  const [cx, cy] = best;
  if (inside(cx, cy, rings)) return [cx, cy];
  // scanline: every crossing of y = cy, sorted; even-odd pairs are inside stretches
  const xs: number[] = [];
  for (const n of rings) {
    for (let i = 0, j = n.length - 2; i < n.length; j = i, i += 2) {
      const xi = n[i], yi = n[i + 1], xj = n[j], yj = n[j + 1];
      if ((yi > cy) !== (yj > cy)) xs.push(((xj - xi) * (cy - yi)) / (yj - yi) + xi);
    }
  }
  xs.sort((a, b) => a - b);
  let mid: [number, number] | null = null, wide = -1;
  for (let i = 0; i + 1 < xs.length; i += 2) if (xs[i + 1] - xs[i] > wide) { wide = xs[i + 1] - xs[i]; mid = [(xs[i] + xs[i + 1]) / 2, cy]; }
  return mid ?? [cx, cy];
}

/** A label point inside the view (with a margin so the text is not cut at the edge), or null. */
export function labelPoint(pt: [number, number] | null, view: Box, margin = 0.04): [number, number] | null {
  if (!pt) return null;
  const mx = (view.x1 - view.x0) * margin, my = (view.y1 - view.y0) * margin;
  return pt[0] > view.x0 + mx && pt[0] < view.x1 - mx && pt[1] > view.y0 + my && pt[1] < view.y1 - my ? pt : null;
}

const points = (d: string): number[] => (d.match(/-?\d+(?:\.\d+)?/g) ?? []).map(Number);

function segDist2(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
  const dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy;
  const t = L ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / L)) : 0;
  const x = ax + t * dx - px, y = ay + t * dy - py;
  return x * x + y * y;
}

/** True when some outline point of `a` lies within `tol` of an outline EDGE of `b`, or the other way round. */
function near(a: number[], b: number[], tol: number): boolean {
  const t2 = tol * tol;
  for (const [p, q] of [[a, b], [b, a]]) {
    for (let i = 0; i + 1 < p.length; i += 2) {
      for (let j = 0; j + 3 < q.length; j += 2) {
        if (segDist2(p[i], p[i + 1], q[j], q[j + 1], q[j + 2], q[j + 3]) <= t2) return true;
      }
    }
  }
  return false;
}

/** Districts that border `code`: an outline point of one lies within `tol` map units of an outline edge of the other.
 *  The outlines are simplified one by one, so a shared border is near, not identical; `tol` absorbs that (0.4% of the
 *  map's width by default). Each ring is read separately (an island's last point never joins the next ring's first). */
export function bordering(paths: Record<string, string>, code: string, w: number, tol = w * 0.004): string[] {
  const rings = (d: string) => d.split("M").filter(Boolean).map(points);
  const mb = pathBox(paths[code] ?? "");
  if (!mb) return [];
  const mine = rings(paths[code]);
  const out: string[] = [];
  for (const [d, p] of Object.entries(paths)) {
    if (d === code) continue;
    const b = pathBox(p);
    if (!b || b.x0 > mb.x1 + tol || b.x1 < mb.x0 - tol || b.y0 > mb.y1 + tol || b.y1 < mb.y0 - tol) continue;
    const theirs = rings(p);
    if (mine.some((a) => theirs.some((t) => near(a, t, tol)))) out.push(d);
  }
  return out;
}
