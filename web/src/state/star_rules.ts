// Which session a starred bill belongs to: the PURE half of tracking.ts (no imports), so the bare-node golden runs
// the real code. A bill number means nothing without its session: HB 1 of 2025-26 is not HB 1 of 2027-28.
//
// Stars are kept per NUMBERING: the span in which one number means one bill. Usually that is the session itself; a
// state whose next session continues the same bills says so in its settings (StateConfig.billNumbering).

export interface StarSet {
  ids: string[];      // starred now
  auto: string[];     // already starred once because the team took a position; un-starring one later sticks
  unsure: string[];   // of `ids`: starred before stars recorded their session, and this number was used in two sessions
}
export interface StarStore {
  v: 2;
  sets: Record<string, StarSet>;
  /** Old stars that match no bill of the session they would belong to. Nothing is starred by them; they are kept. */
  unplaced: string[];
}

/** What the page saved before stars recorded their session: bill numbers only. */
export interface OldStars { ids: string[]; auto: string[] }

export const NO_STARS: StarSet = { ids: [], auto: [], unsure: [] };
export const emptyStore = (): StarStore => ({ v: 2, sets: {}, unplaced: [] });
const texts = (v: unknown): string[] => (Array.isArray(v) ? [...new Set(v.filter((x): x is string => typeof x === "string" && x !== ""))] : []);

/** A saved list of ids. `null` = nothing saved. Throws when something is saved but is not a list. */
export function readIds(raw: string | null): string[] {
  if (raw === null) return [];
  const v = JSON.parse(raw);
  if (!Array.isArray(v)) throw new Error("the saved stars are not a list");   // a bare "HB1" must never become H, B, 1
  return texts(v);
}

/** The saved store. `null` = never saved. Throws when something is saved but is not a store. */
export function readStore(raw: string | null): StarStore | null {
  if (raw === null) return null;
  const v = JSON.parse(raw);
  if (!v || v.v !== 2 || typeof v.sets !== "object" || v.sets === null || Array.isArray(v.sets)) throw new Error("the saved stars have an unknown shape");
  const sets: Record<string, StarSet> = {};
  for (const [k, s] of Object.entries(v.sets as Record<string, Partial<StarSet> | null>)) sets[k] = { ids: texts(s?.ids), auto: texts(s?.auto), unsure: texts(s?.unsure) };
  return { v: 2, sets, unplaced: texts(v.unplaced) };
}

/**
 * Give the old stars their session, once.
 * `savedUnder` = the only numbering this state's site had ever shown while the old list was in use, or null when it
 * had shown two, so a number could mean either bill.
 *  - known, and it is the one open now: a star on a bill in the list is that bill; any other is kept as unplaced.
 *  - known, but the site has moved on: every star stays with the session it was made in, and none reaches this one.
 *  - null: a star on a bill in the list stays starred, marked unsure; any other is kept as unplaced.
 */
export function placeOldStars(old: OldStars, savedUnder: string | null, open: string, listed: ReadonlySet<string>): StarStore {
  const store = emptyStore();
  if (!old.ids.length && !old.auto.length) return store;
  if (savedUnder !== null && savedUnder !== open) {
    store.sets[savedUnder] = { ids: old.ids, auto: old.auto, unsure: [] };
    return store;
  }
  const here = old.ids.filter((id) => listed.has(id));
  store.unplaced = old.ids.filter((id) => !listed.has(id));
  store.sets[open] = savedUnder === null
    ? { ids: here, auto: [], unsure: here }     // which positions starred them is as unsure as the stars are
    : { ids: here, auto: old.auto.filter((id) => listed.has(id)), unsure: [] };
  return store;
}

const withSet = (s: StarStore, key: string, set: StarSet): StarStore => ({ ...s, sets: { ...s.sets, [key]: set } });

/** Star or un-star one bill of the open session. Either way the person has now looked at it, so it is no longer unsure. */
export function setStar(s: StarStore, key: string, id: string, on: boolean): StarStore {
  const cur = s.sets[key] ?? NO_STARS;
  const rest = cur.ids.filter((x) => x !== id);
  return withSet(s, key, { ...cur, ids: on ? [...rest, id] : rest, unsure: cur.unsure.filter((x) => x !== id) });
}

/** Star the bills the team has a position on, each once; `force` stars it again (a position just saved here). Positions
 *  are stored with their session, so a position also settles an unsure star. Returns the SAME store when nothing changed. */
export function starPositioned(s: StarStore, key: string, ids: Iterable<string>, force: boolean): StarStore {
  const cur = s.sets[key] ?? NO_STARS, all = [...new Set(ids)];
  const auto = new Set(cur.auto), starred = new Set(cur.ids);
  const fresh = all.filter((id) => force || !auto.has(id));
  const unsure = cur.unsure.filter((id) => !all.includes(id));
  if (!fresh.length && unsure.length === cur.unsure.length) return s;
  for (const id of fresh) { auto.add(id); starred.add(id); }
  return withSet(s, key, { ids: [...starred], auto: [...auto], unsure });
}

/** Stars that are kept but belong to another session than the open one. */
export const starsElsewhere = (s: StarStore, key: string): number =>
  s.unplaced.length + Object.entries(s.sets).reduce((n, [k, set]) => n + (k === key ? 0 : set.ids.length), 0);
