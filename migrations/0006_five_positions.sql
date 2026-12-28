-- Five positions, a separate "involved" star, and a history of changes (owner 2026-12-16).
--
-- ADDITIVE: the old `positions` table is only read here, never changed or dropped, so every entry the team saved stays
-- exactly where it was and going back to the old site loses nothing. The entries are COPIED into `bill_positions`:
--   supporting -> support · watching -> watching · opposing -> oppose
--   involved   -> the star, with NO position. "Involved" said we wrote the bill, not whether we back it as it stands
--                 now, so the position is left unset for the team to choose (never guessed).
-- A cleared position keeps its row (stance NULL, involved 0), so running the copy again can never bring it back.
--
-- worker/positions.js runs these exact statements before first use (as worker/teamdb.js does for 0005), so a deploy that
-- lands before this file is applied still works; applying it is harmless either way. worker/test_positions.mjs holds
-- the two copies equal and runs them on a real SQLite engine.

CREATE TABLE IF NOT EXISTS bill_positions (
  state        TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  session_code TEXT NOT NULL,
  bill_number  TEXT NOT NULL,
  stance       TEXT CHECK (stance IS NULL OR stance IN ('support','support_if_amended','watching','oppose_unless_amended','oppose')),
  involved     INTEGER NOT NULL DEFAULT 0 CHECK (involved IN (0,1)),
  updated_at   TEXT NOT NULL,
  updated_by   TEXT NOT NULL,
  PRIMARY KEY (state, session_code, bill_number)
);

CREATE TABLE IF NOT EXISTS position_history (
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
);

CREATE INDEX IF NOT EXISTS idx_position_history_bill ON position_history (state, session_code, bill_number, id DESC);

INSERT INTO position_history (state, session_code, bill_number, at, actor, from_stance, to_stance, from_involved, to_involved)
SELECT p.state, p.session_code, p.bill_number, p.updated_at, p.updated_by, NULL,
       CASE p.stance WHEN 'supporting' THEN 'support' WHEN 'watching' THEN 'watching' WHEN 'opposing' THEN 'oppose' END,
       0, CASE p.stance WHEN 'involved' THEN 1 ELSE 0 END
  FROM positions p
 WHERE NOT EXISTS (SELECT 1 FROM bill_positions b
                    WHERE b.state = p.state AND b.session_code = p.session_code AND b.bill_number = p.bill_number);

INSERT OR IGNORE INTO bill_positions (state, session_code, bill_number, stance, involved, updated_at, updated_by)
SELECT p.state, p.session_code, p.bill_number,
       CASE p.stance WHEN 'supporting' THEN 'support' WHEN 'watching' THEN 'watching' WHEN 'opposing' THEN 'oppose' END,
       CASE p.stance WHEN 'involved' THEN 1 ELSE 0 END, p.updated_at, p.updated_by
  FROM positions p;
