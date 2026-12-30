// Team access through the database (worker/teamdb.js) -- invite links and ask-to-join, end to end through the Worker.
// Run: node worker/test_teamdb.mjs
//
// Proves: a volunteer can join with a link or by asking, and an admin decides in one click; the owner list is never
// needed for that and never at risk from it; every way the database can fail still keeps strangers out.
import worker from "./index.js";
import { COOKIE, CSRF_HEADER, createSession, sha256hex, __resetForTest } from "./session.js";
import { __resetTeamForTest, resolveMember } from "./teamdb.js";
import { fakeDb } from "./fake_team_d1.mjs";

let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  ok ? pass++ : fail++;
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : `  got ${JSON.stringify(got)} want ${JSON.stringify(want)}`}`);
};

const OWNER = "owner@example.org";
const LISTED = "listed@example.org";   // on TEAM_EMAILS: a break-glass MEMBER, not an owner
const env0 = () => ({ GOOGLE_CLIENT_ID: "cid", OWNER_EMAILS: OWNER, TEAM_EMAILS: LISTED, BILL_TRACKER_STATE: "PA", DB: fakeDb(),
  ASSETS: { fetch: async () => new Response("spa") } });
const signIn = async (env, email) => {
  const setCookie = await createSession(env.DB, email, email.split("@")[0]);
  return setCookie.split(";")[0].split("=")[1];
};
const call = async (env, cookie, path, { method = "GET", body } = {}) => {
  const headers = new Headers({ Cookie: `${COOKIE}=${cookie}`, [CSRF_HEADER]: "1" });
  if (body !== undefined) headers.set("content-type", "application/json");
  const res = await worker.fetch(new Request("https://pa.example/api" + path,
    { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }), env, {});
  return { status: res.status, body: await res.json().catch(() => null) };
};

__resetForTest(); __resetTeamForTest();
const env = env0();
const owner = await signIn(env, OWNER);
const vol = await signIn(env, "vol@example.org");
const vol2 = await signIn(env, "vol2@example.org");
const eve = await signIn(env, "eve@example.org");

console.log("1. A stranger is out, and can see why");
is("stranger: positions 403", (await call(env, eve, "/bill-positions?state=PA")).status, 403);
is("stranger: status says not_member, no request", (await call(env, eve, "/team/status")).body, { membership: "not_member", request: null });
is("stranger: admin screen 403", (await call(env, eve, "/team")).status, 403);
is("owner: status member/owner", (await call(env, owner, "/team/status")).body, { membership: "member", role: "owner" });

console.log("2. Invite link");
const made = await call(env, owner, "/team/invites", { method: "POST", body: { max_uses: 2, days: 7 } });
is("owner makes a 2-use link", made.status, 201);
is("the secret is returned once, 64 hex", /^[0-9a-f]{64}$/.test(made.body.token), true);
is("only its hash is stored", env.DB.invites[0].token_hash === await sha256hex(made.body.token) && !JSON.stringify(env.DB.invites).includes(made.body.token), true);
is("bad token shape -> 400", (await call(env, vol, "/team/join", { method: "POST", body: { token: "nope" } })).status, 400);
is("unknown token -> 410 invalid", (await call(env, vol, "/team/join", { method: "POST", body: { token: "a".repeat(64) } })).body.reason, "invalid");
is("vol joins", (await call(env, vol, "/team/join", { method: "POST", body: { token: made.body.token } })).status, 201);
is("vol is now a member (positions 200)", (await call(env, vol, "/bill-positions?state=PA&session=20261")).status, 200);
is("vol joining again spends no use", (await call(env, vol, "/team/join", { method: "POST", body: { token: made.body.token } })).body.already, true);
is("…uses still 1", env.DB.invites[0].uses, 1);
is("vol2 takes the last use", (await call(env, vol2, "/team/join", { method: "POST", body: { token: made.body.token } })).status, 201);
is("eve: used up -> 410 used_up", (await call(env, eve, "/team/join", { method: "POST", body: { token: made.body.token } })).body.reason, "used_up");
const short = await call(env, owner, "/team/invites", { method: "POST", body: { days: 1 } });
const later = Date.now() + 2 * 86_400_000;
const realNow = Date.now;
Date.now = () => later;
is("expired link -> 410 expired", (await call(env, eve, "/team/join", { method: "POST", body: { token: short.body.token } })).body.reason, "expired");
Date.now = realNow;
const off = await call(env, owner, "/team/invites", { method: "POST", body: {} });
is("revoke a link", (await call(env, owner, `/team/invites?id=${off.body.id}`, { method: "DELETE" })).status, 200);
is("revoked link -> 410 revoked", (await call(env, eve, "/team/join", { method: "POST", body: { token: off.body.token } })).body.reason, "revoked");
is("eve is still out", (await call(env, eve, "/bill-positions?state=PA")).status, 403);
is("max_uses over the cap -> 400", (await call(env, owner, "/team/invites", { method: "POST", body: { max_uses: 101 } })).status, 400);
is("days over 14 -> 400", (await call(env, owner, "/team/invites", { method: "POST", body: { days: 30 } })).status, 400);
is("a member (not admin) cannot make links", (await call(env, vol, "/team/invites", { method: "POST", body: {} })).status, 403);

// PR #305 Codex P2: spending the use and adding the person commit together (one D1 batch), or neither happens.
const once = await call(env, owner, "/team/invites", { method: "POST", body: {} });   // 1 use
const sam = await signIn(env, "sam@example.org");
const auditBefore = env.DB.audit.length;
env.DB.failNext(/^INSERT INTO team_members/);
is("a membership write that fails -> 500", (await call(env, sam, "/team/join", { method: "POST", body: { token: once.body.token } })).status, 500);
is("…the one-use link is NOT spent", env.DB.invites.find((i) => i.id === once.body.id).uses, 0);
is("…nobody was added", env.DB.members.has("PA|sam@example.org"), false);
is("…no audit row claims a join", env.DB.audit.length, auditBefore);
env.DB.failNext(/^UPDATE team_invites SET uses/);
is("a claim that fails after the membership write -> 500", (await call(env, sam, "/team/join", { method: "POST", body: { token: once.body.token } })).status, 500);
is("…the membership write rolled back with it", env.DB.members.has("PA|sam@example.org"), false);
is("the retry joins", (await call(env, sam, "/team/join", { method: "POST", body: { token: once.body.token } })).status, 201);
is("…spending exactly one use", env.DB.invites.find((i) => i.id === once.body.id).uses, 1);

console.log("3. Ask to join, and an admin decides");
is("eve asks", (await call(env, eve, "/team/request", { method: "POST", body: { note: "From the Pittsburgh chapter" } })).status, 201);
is("asking twice is harmless", (await call(env, eve, "/team/request", { method: "POST", body: {} })).body, { ok: true, request: "pending" });
is("eve's status: pending", (await call(env, eve, "/team/status")).body.request, "pending");
is("pending is not membership", (await call(env, eve, "/bill-positions?state=PA")).status, 403);
const list = await call(env, owner, "/team");
is("owner sees eve's request with her note", list.body.requests.map((r) => [r.email, r.note]), [["eve@example.org", "From the Pittsburgh chapter"]]);
is("owner sees every link-joined member, with districts", list.body.members.map((m) => [m.email, m.district_house ?? null]).sort(), [["sam@example.org", null], ["vol2@example.org", null], ["vol@example.org", "12"]]);
is("live invites listed without secrets", list.body.invites.every((i) => !("token" in i) && !("token_hash" in i)), true);
is("a member cannot approve", (await call(env, vol, "/team/decide", { method: "POST", body: { email: "eve@example.org", decision: "approve" } })).status, 403);
is("owner declines", (await call(env, owner, "/team/decide", { method: "POST", body: { email: "eve@example.org", decision: "decline" } })).body.status, "declined");
is("declined cannot ask again", (await call(env, eve, "/team/request", { method: "POST", body: {} })).body.reason, "declined");
await new Promise((r) => setTimeout(r, 3));   // a link made in the very same millisecond as the no counts as before it, the safe way round; no person is that quick
const again = await call(env, owner, "/team/invites", { method: "POST", body: {} });
is("…but an invite still works for her", (await call(env, eve, "/team/join", { method: "POST", body: { token: again.body.token } })).status, 201);

console.log("4. Who may do what");
is("owner makes vol an admin", (await call(env, owner, "/team/members", { method: "PUT", body: { email: "vol@example.org", role: "admin" } })).body.role, "admin");
is("vol (admin) sees the screen, not owner addresses", (await call(env, vol, "/team")).body.owners, null);
is("admin cannot make admins", (await call(env, vol, "/team/members", { method: "PUT", body: { email: "vol2@example.org", role: "admin" } })).status, 403);
is("admin adds someone by email", (await call(env, vol, "/team/members", { method: "POST", body: { email: "New@Example.org" } })).status, 201);
is("…stored lowercased", env.DB.members.has("PA|new@example.org"), true);
is("admin removes a member", (await call(env, vol, "/team/members?email=vol2@example.org", { method: "DELETE" })).status, 200);
is("removed member is out at once (same cookie)", (await call(env, vol2, "/bill-positions?state=PA")).status, 403);
is("removed member may ask again", (await call(env, vol2, "/team/request", { method: "POST", body: {} })).status, 201);
// Someone an admin turned away cannot come back through a link that was already out there, whatever they do first.
{
  const wait = () => new Promise((ok) => setTimeout(ok, 3));       // a link and a removal are never the same millisecond here
  const join = async (who, link) => { const r = await call(env, who, "/team/join", { method: "POST", body: { token: link.body.token } }); return [r.status, r.body.reason ?? null]; };
  const link = () => call(env, owner, "/team/invites", { method: "POST", body: { max_uses: 5 } });
  const kim = await signIn(env, "kim@example.org"), lee = await signIn(env, "lee@example.org"), meg = await signIn(env, "meg@example.org");
  const old = await link(); await wait();
  is("kim joins with a 5-use link", await join(kim, old), [201, null]);
  env.DB.failNext(/^INSERT INTO team_audit/);
  is("a removal whose record fails -> 500", (await call(env, owner, "/team/members?email=kim@example.org", { method: "DELETE" })).status, 500);
  is("…and nothing changed: she is still on the team", (await call(env, kim, "/bill-positions?state=PA&session=1")).status, 200);
  await call(env, owner, "/team/members?email=kim@example.org", { method: "DELETE" });
  is("removed, the same link does not let her back in", await join(kim, old), [410, "invalid"]);
  is("…and spends no use", env.DB.invites.find((i) => i.id === old.body.id).uses, 1);
  await call(env, kim, "/team/request", { method: "POST", body: {} });
  is("…nor after asking to join", await join(kim, old), [410, "invalid"]);
  is("…she is still out", (await call(env, kim, "/bill-positions?state=PA&session=1")).status, 403);
  await call(env, lee, "/team/request", { method: "POST", body: {} });
  await call(env, owner, "/team/decide", { method: "POST", body: { email: "lee@example.org", decision: "decline" } });
  is("someone declined cannot use a link that was already out", await join(lee, old), [410, "invalid"]);
  is("everyone else still can", await join(meg, old), [201, null]);
  await wait();
  is("a link made after the removal lets her in", await join(kim, await link()), [201, null]);
  await call(env, owner, "/team/members", { method: "PUT", body: { email: "meg@example.org", role: "admin" } });
  const kept = await call(env, meg, "/team/invites", { method: "POST", body: { max_uses: 5 } });
  await call(env, owner, "/team/members?email=meg@example.org", { method: "DELETE" });
  is("the links a removed admin made stop working", await join(lee, kept), [410, "revoked"]);
  const ned = await signIn(env, "ned@example.org"), ona = await signIn(env, "ona@example.org");
  await call(env, owner, "/team/members", { method: "POST", body: { email: "ned@example.org" } });
  await call(env, owner, "/team/members", { method: "PUT", body: { email: "ned@example.org", role: "admin" } });
  const hers = await link(), his = await call(env, ned, "/team/invites", { method: "POST", body: { max_uses: 5 } });
  await call(env, owner, "/team/members", { method: "PUT", body: { email: "ned@example.org", role: "admin" } });
  is("an admin who stays an admin keeps their links", env.DB.invites.find((i) => i.id === his.body.id).revoked_at, null);
  await call(env, owner, "/team/members", { method: "PUT", body: { email: "ned@example.org", role: "member" } });
  is("the links of someone no longer an admin stop working", await join(ona, his), [410, "revoked"]);
  is("…and nobody else's do", await join(ona, hers), [201, null]);
}
is("nobody acts on an owner", (await call(env, vol, `/team/members?email=${OWNER}`, { method: "DELETE" })).status, 403);
is("nobody changes their own access", (await call(env, vol, "/team/members?email=vol@example.org", { method: "DELETE" })).status, 400);
is("bad email -> 400", (await call(env, vol, "/team/members", { method: "POST", body: { email: "not-an-email" } })).status, 400);
is("every change audited", env.DB.audit.map((x) => x.action).filter((x, i, a) => a.indexOf(x) === i).sort(),
  ["invite_create", "invite_revoke", "join_invite", "member_add", "member_remove", "request", "request_decline", "role_set"]);

console.log("4b. The Cloudflare member list is NOT an owner list");
const listed = await signIn(env, LISTED);
is("TEAM_EMAILS person: member, not owner", (await call(env, listed, "/team/status")).body, { membership: "member", role: "member" });
is("…cannot open the Team screen", (await call(env, listed, "/team")).status, 403);
is("…cannot make invite links", (await call(env, listed, "/team/invites", { method: "POST", body: {} })).status, 403);
is("admins cannot remove them in the app", (await call(env, vol, `/team/members?email=${LISTED}`, { method: "DELETE" })).status, 403);
const ol = await call(env, owner, "/team");
is("owner sees them listed separately", [ol.body.listed, ol.body.listed_count], [[LISTED], 1]);
is("an admin sees only the count", [(await call(env, vol, "/team")).body.listed, (await call(env, vol, "/team")).body.listed_count], [null, 1]);
is("only OWNER_EMAILS people are owners", (await resolveMember(OWNER, env)).role, "owner");

console.log("5. Fails closed");
env.DB.break();
is("DB down: a D1 member reads as unavailable, never member", (await resolveMember("vol@example.org", env)).membership, "unavailable");
is("DB down: the owner is still in (break-glass)", (await resolveMember(OWNER, env)).membership, "member");
env.DB.heal();
is("no lists at all: nobody, not even D1 members", (await resolveMember("vol@example.org", { ...env, TEAM_EMAILS: "", OWNER_EMAILS: "" })).membership, "not_configured");
is("DB down: a TEAM_EMAILS member is still in, as a member", (env.DB.break(), await resolveMember(LISTED, env)), { membership: "member", role: "member" });
env.DB.heal();
is("no state configured: unavailable, never Virginia", (await resolveMember("vol@example.org", { ...env, BILL_TRACKER_STATE: "" })).membership, "unavailable");
is("another state's member is not ours", (await resolveMember("vol@example.org", { ...env, BILL_TRACKER_STATE: "CA" })).membership, "not_member");

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
