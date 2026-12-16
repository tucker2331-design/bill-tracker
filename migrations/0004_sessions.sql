-- Login sessions (worker/session.js, owner 2026-12-16): a signed-in person stays signed in instead of being
-- signed out when Google's one-hour ID token expires. Stores only the SHA-256 of each session id, never the id.
-- The Worker also runs this exact statement (IF NOT EXISTS) before first use, so a deploy that lands before
-- this migration is applied still works; applying it is harmless either way.
CREATE TABLE IF NOT EXISTS sessions (
  id_hash    TEXT PRIMARY KEY,
  email      TEXT NOT NULL,
  name       TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  seen_at    INTEGER NOT NULL,
  expires_at INTEGER NOT NULL
);
