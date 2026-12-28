/**
 * The team's position on each bill, the "involved" star, and who changed what (owner 2026-12-16).
 *
 * Five positions on one scale. "Involved" (we wrote it or got it introduced) is a separate fact, not a position.
 * The browser's copy of the codes and words is web/src/state/positions.ts; worker/test_positions.mjs holds them equal.
 *
 * The first reads after a deploy create the tables and copy the old `positions` rows (migrations/0006_five_positions.sql
 * says how, and why nothing is lost). The old table is never written.
 */
export const STANCE_LABEL = {
  support: "Support",
  support_if_amended: "Support if amended",
  watching: "Watching",
  oppose_unless_amended: "Oppose unless amended",
  oppose: "Oppose",
};

export const POSITIONS_SQL = [
  `CREATE TABLE IF NOT EXISTS bill_positions (
    state        TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
    session_code TEXT NOT NULL,
    bill_number  TEXT NOT NULL,
    stance       TEXT CHECK (stance IS NULL OR stance IN ('support','support_if_amended','watching','oppose_unless_amended','oppose')),
    involved     INTEGER NOT NULL DEFAULT 0 CHECK (involved IN (0,1)),
    updated_at   TEXT NOT NULL,
    updated_by   TEXT NOT NULL,
    PRIMARY KEY (state, session_code, bill_number)
  )`,
  `CREATE TABLE IF NOT EXISTS position_history (
    id            INTEGER PRIMARY KEY,
    state         TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
    session_code  TEXT NOT NULL,
    bill_number   TEXT NOT NULL,
    at            TEXT NOT NULL,
    actor         TEXT NOT NULL,
    from_stance   TEXT,
    to_stance     TEXT,
    from_involved INTEGER NOT NULL,
    to_involved   INTEGER NOT NULL
  )`,
  `CREATE INDEX IF NOT EXISTS idx_position_history_bill ON position_history (state, session_code, bill_number, id DESC)`,
  `INSERT INTO position_history (state, session_code, bill_number, at, actor, from_stance, to_stance, from_involved, to_involved)
  SELECT p.state, p.session_code, p.bill_number, p.updated_at, p.updated_by, NULL,
         CASE p.stance WHEN 'supporting' THEN 'support' WHEN 'watching' THEN 'watching' WHEN 'opposing' THEN 'oppose' END,
         0, CASE p.stance WHEN 'involved' THEN 1 ELSE 0 END
    FROM positions p
   WHERE NOT EXISTS (SELECT 1 FROM bill_positions b
                      WHERE b.state = p.state AND b.session_code = p.session_code AND b.bill_number = p.bill_number)`,
  `INSERT OR IGNORE INTO bill_positions (state, session_code, bill_number, stance, involved, updated_at, updated_by)
  SELECT p.state, p.session_code, p.bill_number,
         CASE p.stance WHEN 'supporting' THEN 'support' WHEN 'watching' THEN 'watching' WHEN 'opposing' THEN 'oppose' END,
         CASE p.stance WHEN 'involved' THEN 1 ELSE 0 END, p.updated_at, p.updated_by
    FROM positions p`,
];

let ensured = false;   // per isolate
export async function ensurePositionTables(db) {
  if (ensured) return;
  await db.batch(POSITIONS_SQL.map((sql) => db.prepare(sql)));   // one transaction: the copy is whole or absent
  ensured = true;
}
export const __resetPositionsForTest = () => { ensured = false; };

const KEY = "state = ?1 AND session_code = ?2 AND bill_number = ?3";

/** Every bill in the session with a position or the star. `updated_*` is the last change of the POSITION. */
export async function listPositions(db, state, session) {
  await ensurePositionTables(db);
  const { results } = await db.prepare(
    // The setter's NAME, from their profile (owner 2026-12-21: "set by Tucker W", never their email). A setter with
    // no profile yet reads as null; the page then says "a teammate", never the address.
    `SELECT p.bill_number, p.stance, p.involved, p.updated_at, u.display_name AS updated_by_name FROM bill_positions p
      LEFT JOIN users u ON u.email = p.updated_by
      WHERE p.state = ?1 AND p.session_code = ?2 AND (p.stance IS NOT NULL OR p.involved = 1)`,
  ).bind(state, session).all();
  return results ?? [];
}

const HISTORY_MAX = 50;
/** One bill's changes, newest first. `more` says when older ones were left out. */
export async function positionHistory(db, state, session, bill) {
  await ensurePositionTables(db);
  const { results } = await db.prepare(
    `SELECT h.id, h.at, h.from_stance, h.to_stance, h.from_involved, h.to_involved, u.display_name AS actor_name
       FROM position_history h LEFT JOIN users u ON u.email = h.actor
      WHERE h.state = ?1 AND h.session_code = ?2 AND h.bill_number = ?3 ORDER BY h.id DESC LIMIT ${HISTORY_MAX + 1}`,
  ).bind(state, session, bill).all();
  const rows = results ?? [];
  return { history: rows.slice(0, HISTORY_MAX), more: rows.length > HISTORY_MAX };
}

/** What a request may change. Returns { change } or { error }: a value we don't know is refused, never coerced. */
export function validateChange(body) {
  for (const k of ["state", "session_code", "bill_number"]) {
    if (typeof body?.[k] !== "string" || !body[k]) return { error: "state, session_code and bill_number are required" };
  }
  if (!/^[A-Z]{2}$/.test(body.state)) return { error: "state must be two capital letters" };
  const change = {};
  if ("stance" in body) {
    if (body.stance !== null && !(typeof body.stance === "string" && Object.hasOwn(STANCE_LABEL, body.stance))) {
      return { error: `stance must be null or one of ${Object.keys(STANCE_LABEL).join(", ")}` };
    }
    change.stance = body.stance;
  }
  if ("involved" in body) {
    if (typeof body.involved !== "boolean") return { error: "involved must be true or false" };
    change.involved = body.involved ? 1 : 0;
  }
  if (!Object.keys(change).length) return { error: "nothing to change: send stance, involved or both" };
  return { change };
}

/** Marking a bill we have no position on as involved also starts it at Watching (approved 2026-12-16). */
export function nextPosition(cur, change) {
  const next = { stance: cur.stance, involved: cur.involved, ...change };
  if (change.involved === 1 && !cur.involved && !("stance" in change) && next.stance === null) next.stance = "watching";
  return next;
}

/**
 * Save one change and its history line together. Both statements act only if the row still reads as it did a moment
 * ago, so two teammates saving at once cannot write a history that did not happen. Returns { conflict: true } then.
 */
export async function changePosition(db, body, change, email, now = new Date()) {
  await ensurePositionTables(db);
  const key = [body.state, body.session_code, body.bill_number];
  const row = await db.prepare(`SELECT stance, involved, updated_at, updated_by FROM bill_positions WHERE ${KEY}`).bind(...key).first();
  const cur = row ? { stance: row.stance, involved: row.involved } : { stance: null, involved: 0 };
  const next = nextPosition(cur, change);
  if (next.stance === cur.stance && next.involved === cur.involved) return { ...next, unchanged: true };
  const at = now.toISOString();
  const moved = next.stance !== cur.stance || !row;   // the star alone does not change who set the position, or when
  const [setAt, setBy] = moved ? [at, email] : [row.updated_at, row.updated_by];
  const out = await db.batch([
    db.prepare(
      `INSERT INTO position_history (state, session_code, bill_number, at, actor, from_stance, to_stance, from_involved, to_involved)
       SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9
        WHERE (SELECT stance FROM bill_positions WHERE ${KEY}) IS ?6
          AND COALESCE((SELECT involved FROM bill_positions WHERE ${KEY}), 0) = ?8`,
    ).bind(...key, at, email, cur.stance, next.stance, cur.involved, next.involved),
    db.prepare(
      `INSERT INTO bill_positions (state, session_code, bill_number, stance, involved, updated_at, updated_by)
       VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
       ON CONFLICT (state, session_code, bill_number)
       DO UPDATE SET stance = ?4, involved = ?5, updated_at = ?6, updated_by = ?7 WHERE stance IS ?8 AND involved = ?9`,
    ).bind(...key, next.stance, next.involved, setAt, setBy, cur.stance, cur.involved),
  ]);
  return out[1]?.meta?.changes === 1 ? { ...next } : { conflict: true };
}

/** "involved · support if amended", for the Slack digest. */
export const positionWords = (p) =>
  [p.involved ? "involved" : "", p.stance ? (STANCE_LABEL[p.stance] ?? p.stance).toLowerCase() : ""].filter(Boolean).join(" · ");
