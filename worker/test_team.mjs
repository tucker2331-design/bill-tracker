/** Team gate tests. Run: node worker/test_team.mjs */
import { membership, teamGateFor, teamSet } from "./team.js";
import { resolveMember } from "./teamdb.js";
import { readFileSync } from "node:fs";

let pass = 0, fail = 0;
const is = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  console.log(`  ${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : ` (got ${JSON.stringify(got)}, want ${JSON.stringify(want)})`}`);
  ok ? pass++ : fail++;
};
const env = { TEAM_EMAILS: " Tucker@Example.org, dana@example.org ;x" };

// FAIL CLOSED: a missing or empty list is "not_configured", never "member", and never "not_member" either.
is("unset -> not_configured",            membership("a@b.c", {}), "not_configured");
is("empty -> not_configured",            membership("a@b.c", { TEAM_EMAILS: "  " }), "not_configured");
is("junk only -> not_configured",        membership("a@b.c", { TEAM_EMAILS: "nobody, , ;" }), "not_configured");
is("non-string secret -> not_configured", membership("a@b.c", { TEAM_EMAILS: 42 }), "not_configured");
is("null env -> not_configured",         membership("a@b.c", null), "not_configured");
// Membership is exact on the normalised address.
is("member, case-insensitive",           membership("tucker@example.org", env), "member");
is("member, padded",                     membership("  DANA@example.org ", env), "member");
is("stranger -> not_member",             membership("eve@example.org", env), "not_member");
is("suffix trick -> not_member",         membership("xtucker@example.org", env), "not_member");
is("empty email -> not_member",          membership("", env), "not_member");
is("entries without @ dropped",          [...teamSet(env)].sort(), ["dana@example.org", "tucker@example.org"]);
// OWNER_EMAILS alone also configures the team (owners are members); the two lists never merge into one role.
is("owner list only -> owner is member",  membership("boss@example.org", { OWNER_EMAILS: "boss@example.org" }), "member");
is("owner list only -> stranger not",     membership("eve@example.org", { OWNER_EMAILS: "boss@example.org" }), "not_member");
// The gate the Worker applies, on the membership resolved for the caller (owner list first; no DB needed for it).
const gate = async (path, email, e) => teamGateFor(path, await resolveMember(email, e));
is("positions: stranger -> 403",         (await gate("/bill-positions", "eve@example.org", env))?.status, 403);
is("positions: no DB -> unavailable",    (await gate("/bill-positions", "eve@example.org", env))?.body.reason, "unavailable");
is("interactions: unconfigured -> 403",  (await gate("/interactions", "tucker@example.org", {}))?.body.reason, "not_configured");
is("positions: owner -> proceed",        await gate("/bill-positions", "tucker@example.org", env), null);
is("/me: open to any signed-in user",    await gate("/me", "eve@example.org", {}), null);
is("/team/join: open to any signed-in user", await gate("/team/join", "eve@example.org", env), null);
is("/team (admin screen): gated",        (await gate("/team", "eve@example.org", env))?.status, 403);
is("unknown route: still gated",         (await gate("/anything-new", "eve@example.org", env))?.status, 403);
is("garbage membership: refused",        teamGateFor("/bill-positions", { membership: "maybe" })?.status, 403);
is("no membership at all: refused",      teamGateFor("/bill-positions", null)?.body.reason, "unavailable");
// The handler must apply the gate BEFORE the first route that touches org data.
const src = readFileSync(new URL("./index.js", import.meta.url), "utf8");
const gateAt = src.indexOf("teamGateFor(path, me)");
const firstOrgRoute = src.indexOf('path === "/bill-positions"');
is("gate precedes the first org route in index.js", gateAt > 0 && gateAt < firstOrgRoute, true);
is("gate follows authentication",        src.indexOf("await authenticate(request, env)") > 0 && src.indexOf("await authenticate(request, env)") < gateAt, true);

console.log(`\n${fail ? `${fail} FAILED` : "ALL PASS"} (${pass} ok)`);
process.exit(fail ? 1 : 0);
