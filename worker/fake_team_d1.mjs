// A fake D1 for team access: exactly the statements worker/session.js and worker/teamdb.js send, and nothing else
// (an unknown statement THROWS, so a new query cannot pass a test by being ignored). The SQL itself is proven on a
// real SQLite engine by test_team_sql.py; this fake proves the rules. Shared by worker/test_teamdb.mjs and
// tools/e2e/team_access.mjs.

/** A fake D1 that understands exactly the statements session.js and teamdb.js send -- and nothing else. */
export function fakeDb() {
  const sessions = new Map();
  const members = new Map();   // `${state}|${email}` -> row
  const invites = [];
  const audit = [];
  const users = new Map([["vol@example.org", { display_name: "Val", district_house: "12" }]]);
  let broken = false;
  const prepare = (sql) => {
    const q = sql.replace(/\s+/g, " ").trim();
    let a = [];
    const st = {
      bind: (...x) => { a = x; return st; },
      async run() {
        if (broken) throw new Error("D1_ERROR: database unavailable");
        if (/^CREATE TABLE/.test(q)) return { meta: {} };
        if (/^DELETE FROM sessions WHERE expires_at/.test(q)) return { meta: {} };
        if (/^INSERT INTO sessions/.test(q)) { const [h, email, name, c, s, e] = a; sessions.set(h, { email, name, created_at: c, seen_at: s, expires_at: e }); return { meta: {} }; }
        if (/^UPDATE sessions/.test(q)) return { meta: {} };
        if (/^INSERT INTO team_audit/.test(q)) { audit.push({ state: a[0], actor: a[2], action: a[3], target: a[4], detail: a[5] }); return { meta: {} }; }
        if (/^INSERT INTO team_members/.test(q)) {
          const [state, email, role, status, name, note, via, requested_at, updated_at, updated_by] = a;
          const k = `${state}|${email}`, old = members.get(k);
          members.set(k, { state, email, role, status, via, updated_at, updated_by,
            name: name ?? old?.name ?? null, note: note ?? old?.note ?? null,
            requested_at: requested_at ?? old?.requested_at ?? null });
          return { meta: { changes: 1 } };
        }
        if (/^UPDATE team_invites SET uses = uses \+ 1/.test(q)) {
          const [hash, state, now] = a;
          const inv = invites.find((i) => i.token_hash === hash && i.state === state && i.revoked_at == null
            && i.expires_at > now && i.uses < i.max_uses);
          if (inv) inv.uses++;
          return { meta: { changes: inv ? 1 : 0 } };
        }
        if (/^INSERT INTO team_invites/.test(q)) {
          const [id, token_hash, state, created_by, created_at, expires_at, max_uses] = a;
          invites.push({ id, token_hash, state, created_by, created_at, expires_at, max_uses, uses: 0, revoked_at: null });
          return { meta: { changes: 1 } };
        }
        if (/^UPDATE team_invites SET revoked_at/.test(q)) {
          const [now, id, state] = a;
          const inv = invites.find((i) => i.id === id && i.state === state && i.revoked_at == null);
          if (inv) inv.revoked_at = now;
          return { meta: { changes: inv ? 1 : 0 } };
        }
        throw new Error("fake D1: unexpected run " + q);
      },
      async first() {
        if (broken) throw new Error("D1_ERROR: database unavailable");
        if (/^SELECT email, name, created_at, seen_at, expires_at FROM sessions|FROM sessions WHERE id_hash/.test(q)) {
          return sessions.get(a[0]) ?? null;
        }
        if (/^SELECT (role, status|email, role, status) FROM team_members WHERE state = \? AND email = \?/.test(q)) {
          return members.get(`${a[0]}|${a[1]}`) ?? null;
        }
        if (/^SELECT email, display_name, home_state/.test(q)) return users.has(a[0]) ? { email: a[0], ...users.get(a[0]) } : null;
        if (/^SELECT expires_at, revoked_at, uses, max_uses FROM team_invites/.test(q)) {
          return invites.find((i) => i.token_hash === a[0] && i.state === a[1]) ?? null;
        }
        if (/^SELECT COUNT\(\*\) AS n FROM team_invites/.test(q)) {
          return { n: invites.filter((i) => i.state === a[0] && i.revoked_at == null && i.expires_at > a[1] && i.uses < i.max_uses).length };
        }
        throw new Error("fake D1: unexpected first " + q);
      },
      async all() {
        if (broken) throw new Error("D1_ERROR: database unavailable");
        if (/^SELECT bill_number, stance, updated_at, updated_by FROM positions/.test(q)) return { results: [] };
        if (/FROM team_members m LEFT JOIN users u/.test(q)) {
          return { results: [...members.values()].filter((m) => m.state === a[0] && (m.status === "active" || m.status === "pending"))
            .map((m) => ({ ...m, ...(users.get(m.email) ?? {}) })) };
        }
        if (/^SELECT id, created_by, created_at, expires_at, max_uses, uses FROM team_invites/.test(q)) {
          return { results: invites.filter((i) => i.state === a[0] && i.revoked_at == null && i.expires_at > a[1] && i.uses < i.max_uses)
            .map(({ id, created_by, created_at, expires_at, max_uses, uses }) => ({ id, created_by, created_at, expires_at, max_uses, uses })) };
        }
        throw new Error("fake D1: unexpected all " + q);
      },
    };
    return st;
  };
  return { prepare, sessions, members, invites, audit, users, break: () => { broken = true; }, heal: () => { broken = false; } };
}

