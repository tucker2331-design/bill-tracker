// Login sessions (worker/session.js) and their wiring in index.js. Run: node worker/test_session.mjs
//
// Proves the thing the owner hit (2026-12-16): a signed-in person is still signed in later -- the cookie, not
// Google's one-hour token, carries them -- and that the cookie path stays closed where it must be: expired,
// capped, unknown, cross-site writes, and a cookie that tries to mint another session.
import worker from "./index.js";
import { COOKIE, CSRF_HEADER, createSession, lookupSession, readCookie, sha256hex, __resetForTest } from "./session.js";

let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  ok ? pass++ : fail++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `  got ${JSON.stringify(got)} want ${JSON.stringify(want)}`}`);
};

/** A fake D1 that understands exactly the statements session.js and the positions routes send. */
function fakeDb() {
  const rows = new Map();
  const log = [];
  const prepare = (sql) => {
    let args = [];
    const st = {
      bind: (...a) => { args = a; return st; },
      async run() {
        log.push(sql.split(/\s+/).slice(0, 3).join(" "));
        if (/^CREATE TABLE/.test(sql)) return {};
        if (/^DELETE FROM sessions WHERE expires_at/.test(sql)) { for (const [k, r] of rows) if (r.expires_at < args[0]) rows.delete(k); return {}; }
        if (/^DELETE FROM sessions WHERE id_hash/.test(sql)) { rows.delete(args[0]); return {}; }
        if (/^INSERT INTO sessions/.test(sql)) { const [id_hash, email, name, created_at, seen_at, expires_at] = args; rows.set(id_hash, { email, name, created_at, seen_at, expires_at }); return {}; }
        if (/^UPDATE sessions/.test(sql)) { const r = rows.get(args[2]); if (r) { r.seen_at = args[0]; r.expires_at = args[1]; } return {}; }
        if (/^(CREATE|INSERT( OR IGNORE)? INTO (position_history|bill_positions))/.test(sql)) return { meta: { changes: 1 } };
        throw new Error("fake D1: unexpected " + sql);
      },
      async first() { log.push("SELECT"); if (/FROM bill_positions/.test(sql)) return null; return rows.get(args[0]) ?? null; },
      async all() { return { results: [] }; },
    };
    return st;
  };
  const batch = async (stmts) => { const out = []; for (const x of stmts) out.push(await x.run()); return out; };
  return { prepare, batch, rows, log };
}

const DAY = 86_400_000;
const env0 = () => ({ GOOGLE_CLIENT_ID: "cid", TEAM_EMAILS: "tucker@example.org", DB: fakeDb(),
  ASSETS: { fetch: async () => new Response("spa") } });
const idFrom = (setCookie) => setCookie.split(";")[0].split("=")[1];
const call = (env, path, { method = "GET", cookie, header, body } = {}) => {
  const headers = new Headers();
  if (cookie) headers.set("Cookie", `other=1; ${COOKIE}=${cookie}`);
  if (header) headers.set(CSRF_HEADER, "1");
  return worker.fetch(new Request("https://pa.example" + path, { method, headers, body }), env, {});
};

// ---- session.js ----
{
  __resetForTest();
  const env = env0();
  const t0 = Date.UTC(2026, 11, 16);
  const sc = await createSession(env.DB, "tucker@example.org", "Tucker", t0);
  is("cookie is HttpOnly, Secure, SameSite=Strict, host-only", /HttpOnly/.test(sc) && /Secure/.test(sc) && /SameSite=Strict/.test(sc) && /Path=\//.test(sc) && !/Domain/i.test(sc), true);
  is("cookie lives the 90-day cap, so an active person is not dropped at day 30 (PR #298 review)", /Max-Age=7776000\b/.test(sc), true);
  const id = idFrom(sc);
  is("id is 64 hex chars", /^[0-9a-f]{64}$/.test(id), true);
  is("only the hash is stored", [...env.DB.rows.keys()], [await sha256hex(id)]);
  is("lookup right after", await lookupSession(env.DB, id, t0 + 1000), { email: "tucker@example.org", name: "Tucker" });
  is("still signed in 2 hours later (the bug)", (await lookupSession(env.DB, id, t0 + 2 * 3600e3))?.email, "tucker@example.org");
  is("still signed in 29 days later", (await lookupSession(env.DB, id, t0 + 29 * DAY))?.email, "tucker@example.org");
  is("used on day 29, so it slides: alive on day 50", (await lookupSession(env.DB, id, t0 + 50 * DAY))?.email, "tucker@example.org");
  is("90-day cap from sign-in, however active", await lookupSession(env.DB, id, t0 + 91 * DAY), null);
  is("capped session row is deleted", env.DB.rows.size, 0);
  const id2 = idFrom(await createSession(env.DB, "tucker@example.org", "Tucker", t0));
  is("idle 31 days -> signed out", await lookupSession(env.DB, id2, t0 + 31 * DAY), null);
  is("unknown id -> null", await lookupSession(env.DB, "a".repeat(64), t0), null);
  is("empty id -> null", await lookupSession(env.DB, "", t0), null);
  is("readCookie ignores a malformed value", readCookie(new Request("https://x", { headers: { Cookie: `${COOKIE}=../../etc` } })), "");
}

// ---- wiring through the Worker ----
{
  __resetForTest();
  const env = env0();
  const id = idFrom(await createSession(env.DB, "tucker@example.org", "Tucker"));
  let r = await call(env, "/api/session", { cookie: id });
  is("GET /api/session with cookie -> 200", r.status, 200);
  is("…names the person", (await r.json()).email, "tucker@example.org");
  r = await call(env, "/api/session");
  is("GET /api/session without cookie -> 401", r.status, 401);
  r = await call(env, "/api/bill-positions?state=PA&session=2025", { cookie: id });
  is("org read with cookie -> 200", r.status, 200);
  r = await call(env, "/api/bill-positions", { method: "PUT", cookie: id, body: JSON.stringify({ state: "PA", session_code: "2025", bill_number: "HB 1", stance: "support" }) });
  is("cookie write WITHOUT the client header -> 403 (CSRF)", r.status, 403);
  r = await call(env, "/api/bill-positions", { method: "PUT", cookie: id, header: true, body: JSON.stringify({ state: "PA", session_code: "2025", bill_number: "HB 1", stance: "support" }) });
  is("cookie write WITH the client header -> 200", r.status, 200);
  r = await call(env, "/api/session", { method: "POST", cookie: id, header: true, body: "{}" });
  is("a cookie cannot mint a new session (needs a Google token)", r.status, 401);
  r = await call(env, "/api/session", { method: "POST", body: "{}" });
  is("POST /api/session without the client header -> 403", r.status, 403);
  const off = { ...env, TEAM_EMAILS: "someone-else@example.org" };
  r = await call(off, "/api/bill-positions?state=PA&session=2025", { cookie: id });
  is("taken off the team list -> cut off at once, cookie or not", r.status, 403);
  r = await call(env, "/api/session", { method: "DELETE", cookie: id, header: true });
  is("sign out -> 200", r.status, 200);
  is("…clears the cookie", /Max-Age=0/.test(r.headers.get("set-cookie") || ""), true);
  r = await call(env, "/api/bill-positions?state=PA&session=2025", { cookie: id });
  is("after sign out the old cookie is dead", r.status, 401);
  const broken = { ...env, DB: { prepare: () => { throw new Error("D1 down"); } } };
  r = await call(broken, "/api/bill-positions?state=PA&session=2025", { cookie: id });
  is("D1 down -> 401, never anonymous", r.status, 401);
  r = await call({ ...env, GOOGLE_CLIENT_ID: "" }, "/api/bill-positions?state=PA&session=2025", { cookie: id });
  is("auth unconfigured -> 401 even with a cookie", r.status, 401);
}

// ---- POST /api/session: a REAL signed token starts a session (the success path; worker/test_auth.mjs pattern) ----
{
  const { webcrypto } = await import("node:crypto");
  const { subtle } = webcrypto;
  const b64u = (buf) => Buffer.from(buf).toString("base64url");
  const kp = await subtle.generateKey({ name: "RSASSA-PKCS1-v1_5", modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: "SHA-256" }, true, ["sign", "verify"]);
  const jwks = { keys: [{ ...(await subtle.exportKey("jwk", kp.publicKey)), kid: "k1", alg: "RS256", use: "sig" }] };
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => String(url).includes("googleapis.com/oauth2/v3/certs")
    ? new Response(JSON.stringify(jwks), { status: 200, headers: { "content-type": "application/json" } }) : realFetch(url, init);
  const now = Math.floor(Date.now() / 1000);
  const mint = async (claims) => {
    const h = b64u(JSON.stringify({ alg: "RS256", kid: "k1", typ: "JWT" })), p = b64u(JSON.stringify(claims));
    return `${h}.${p}.${b64u(await subtle.sign("RSASSA-PKCS1-v1_5", kp.privateKey, new TextEncoder().encode(`${h}.${p}`)))}`;
  };
  const claims = { iss: "https://accounts.google.com", aud: "cid", exp: now + 3600, iat: now, email: "Tucker@Example.org", email_verified: true };
  __resetForTest();
  const env = env0();
  const post = (token, header = true) => {
    const headers = new Headers({ Authorization: `Bearer ${token}`, "content-type": "application/json" });
    if (header) headers.set(CSRF_HEADER, "1");
    return worker.fetch(new Request("https://pa.example/api/session", { method: "POST", headers, body: JSON.stringify({ name: "Tucker" }) }), env, {});
  };
  let r = await post(await mint(claims));
  is("valid Google token -> session started", r.status, 200);
  const sc = r.headers.get("set-cookie") || "";
  is("…with an HttpOnly cookie", /HttpOnly/.test(sc) && sc.startsWith(COOKIE + "="), true);
  is("…for the lowercased email", (await r.json()).email, "tucker@example.org");
  r = await call(env, "/api/bill-positions?state=PA&session=2025", { cookie: idFrom(sc) });
  is("that cookie alone reads org data (no token needed)", r.status, 200);
  r = await post(await mint({ ...claims, exp: now - 7200 }));
  is("expired Google token cannot start a session", r.status, 401);
  r = await post(await mint({ ...claims, aud: "other-app" }));
  is("another app's token cannot start a session", r.status, 401);
  globalThis.fetch = realFetch;
}

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
