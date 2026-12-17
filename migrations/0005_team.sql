-- Team access (worker/teamdb.js, owner 2026-12-17): invite links and ask-to-join. TEAM_EMAILS stays the owner
-- (break-glass) list; everyone else is a row here. The Worker also runs these exact statements (IF NOT EXISTS) before
-- first use, so a deploy that lands before this migration is applied still works; applying it is harmless either way.

CREATE TABLE IF NOT EXISTS team_members (
  state        TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  email        TEXT NOT NULL,
  role         TEXT NOT NULL CHECK (role IN ('member','admin')),
  status       TEXT NOT NULL CHECK (status IN ('active','pending','declined','removed')),
  name         TEXT,
  note         TEXT,
  via          TEXT NOT NULL CHECK (via IN ('invite','request','added')),
  requested_at INTEGER,
  updated_at   INTEGER NOT NULL,
  updated_by   TEXT NOT NULL,
  PRIMARY KEY (state, email)
);

CREATE TABLE IF NOT EXISTS team_invites (
  id         TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  state      TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  created_by TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  expires_at INTEGER NOT NULL,
  max_uses   INTEGER NOT NULL CHECK (max_uses BETWEEN 1 AND 100),
  uses       INTEGER NOT NULL DEFAULT 0,
  revoked_at INTEGER
);

CREATE TABLE IF NOT EXISTS team_audit (
  id     INTEGER PRIMARY KEY,
  state  TEXT NOT NULL,
  at     INTEGER NOT NULL,
  actor  TEXT NOT NULL,
  action TEXT NOT NULL,
  target TEXT,
  detail TEXT
);
