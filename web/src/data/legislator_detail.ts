// One district's neighbourhood file (web/districts/<st>/detail/<chamber>/<ddd>.json, written by
// tools/districts/build_detail.py) unpacked into the shape the approved legislator page reads as DETAIL.
//
// The file packs every census block as arrays (a tract's block is 1.3 KB as objects, ~0.25 KB packed); this module
// rebuilds the objects with the SAME rules as tools/districts/build_profiles.py measure_block: share = count / of
// (none when of is 0), "rough estimate" = the census's rule of thumb, coefficient of variation over 30%
// (margin / 1.645 / count > 0.30). Pure and dependency-free so the bare-node golden runs the real code
// (data/__tests__/legislator_detail.regression.mjs).

export interface Block { count: number; moe: number; of: number; share: number | null; unreliable: boolean }
export type MeasureBlock = { people: number; median_income: { value: number | null; moe: number } } & Record<string, unknown>;
export interface Packed { p: number; v: [number, number, number][]; mi: [number | null, number] }

export const DETAIL_KEYS = ["keys", "view", "me", "tracts", "towns", "neighbors", "county", "note", "places",
  "places_unplaced", "zips", "district", "tracts_not_drawn"] as const;

/** One packed census block back to the page's objects. `keys` is the file's own measure order. */
export function unpack(p: Packed | null, keys: string[]): MeasureBlock | null {
  if (p == null) return null;
  if (!Array.isArray(p.v) || p.v.length !== keys.length) throw new Error(`packed block has ${p.v?.length} measures, the file names ${keys.length}`);
  const out: MeasureBlock = { people: p.p, median_income: { value: p.mi[0], moe: p.mi[1] } };
  keys.forEach((k, i) => {
    const [count, moe, of] = p.v[i];
    out[k] = { count, moe, of, share: of ? count / of : null, unreliable: !!count && moe / 1.645 / count > 0.3 } as Block;
  });
  return out;
}

type Raw = Record<string, unknown> & { keys: string[] };

/** The whole file: every census block unpacked; anything missing is an error the page shows, never a blank map. */
export function unpackDetail(raw: unknown): Record<string, unknown> {
  const f = raw as Raw;
  const missing = DETAIL_KEYS.filter((k) => !f || !(k in f));
  if (missing.length) throw new Error(`district file has no ${missing.join(", ")}`);
  const keys = f.keys;
  const un = (x: { m: Packed | null }) => ({ ...x, m: unpack(x.m, keys) });
  const district = f.district as { m: Packed } & Record<string, unknown>;
  return {
    ...f,
    tracts: (f.tracts as { m: Packed }[]).map(un),
    towns: (f.towns as { m: Packed | null }[]).map(un),
    county: un(f.county as { m: Packed }),
    // the approved page reads the district's own row as DETAIL.district[k] (its denominators and rough flags)
    district: { ...unpack(district.m, keys), places: district.places, local: district.local, senate_overlap: district.senate_overlap },
  };
}
