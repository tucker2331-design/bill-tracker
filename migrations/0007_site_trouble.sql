-- How often the site's reads fail for visitors, and how each ended: counts per hour, nothing about a person or a bill.
-- ADDITIVE. worker/trouble.js runs these same statements before first use, so a deploy that lands before this file is applied
-- still works; applying it is harmless either way. worker/test_trouble.mjs holds the two copies equal.

CREATE TABLE IF NOT EXISTS site_trouble (
  hour  TEXT NOT NULL CHECK (hour GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]'),
  state TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  what  TEXT NOT NULL,
  how   TEXT NOT NULL CHECK (how IN ('read','again','copy','failed','unreached','gaveup','unsaved')),
  n     INTEGER NOT NULL,
  PRIMARY KEY (hour, state, what, how)
);

-- one row per failure a page told us about, under the id the page gave it, so one that arrives twice is one row
CREATE TABLE IF NOT EXISTS site_report (
  id    TEXT PRIMARY KEY CHECK (length(id) BETWEEN 8 AND 64),
  hour  TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state GLOB '[A-Z][A-Z]'),
  what  TEXT NOT NULL,
  how   TEXT NOT NULL CHECK (how IN ('unreached','gaveup','unsaved'))
);
