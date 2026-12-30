#!/usr/bin/env python3
"""Team-access SQL against a REAL SQLite engine (D1 is SQLite) -- worker/teamdb.js + migrations/0005_team.sql.

WHY THIS FILE EXISTS
worker/test_teamdb.mjs drives the routes through a fake D1 that pattern-matches each statement. A fake proves the
rules, not the SQL: a typo, a wrong column, or an ON CONFLICT that does not do what the fake does would pass it
and fail in production on the first invite. CI runs Node 20, which has no built-in SQLite, so the real-engine half
lives here, in Python's stdlib sqlite3.

Checks: the migration file and the Worker's own CREATE statements are the same; every statement in teamdb.js
prepares and runs; and the three statements the access rules lean on behave as the rules need (the atomic invite
claim spends exactly one use, never past max_uses or after expiry; the upsert keeps a request's note).

    python3 test_team_sql.py
"""
import pathlib
import re
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent
JS = (ROOT / "worker" / "teamdb.js").read_text(encoding="utf-8")
MIGRATION = (ROOT / "migrations" / "0005_team.sql").read_text(encoding="utf-8")
USERS_DDL = next(line for line in (ROOT / "tools" / "d1" / "console_setup.sql").read_text(encoding="utf-8").splitlines()
                 if line.startswith("CREATE TABLE IF NOT EXISTS users"))

FAILURES = []
_checks = 0


def ok(cond, label):
    global _checks
    _checks += 1
    print(f"  {'✅' if cond else '❌'} {label}")
    if not cond:
        FAILURES.append(label)


squash = lambda s: re.sub(r"\s+", " ", s).replace("( ", "(").replace(" )", ")").strip().rstrip(";")

print("1. One schema: the migration file and the Worker's IF NOT EXISTS statements match")
worker_ddl = re.findall(r"`(CREATE TABLE IF NOT EXISTS team_[\s\S]*?)`", JS)
migration_ddl = [s for s in (x.strip() for x in re.sub(r"--[^\n]*", "", MIGRATION).split(";")) if s]
ok(len(worker_ddl) == 3, f"the Worker creates 3 team tables ({len(worker_ddl)})")
ok([squash(s) for s in worker_ddl] == [squash(s) for s in migration_ddl],
   "migrations/0005_team.sql == TEAM_DDL in worker/teamdb.js")

db = sqlite3.connect(":memory:")
db.execute(USERS_DDL)
for s in migration_ddl:
    db.execute(s)

print("2. Every statement in teamdb.js prepares on a real engine")
# `${claimable}` is the join's shared "is this link claimable" guard; expand it so the SQL run here is the SQL D1 runs.
CLAIMABLE = re.search(r"const claimable = `([\s\S]*?)`;", JS).group(1)
stmts = [m.replace("${claimable}", CLAIMABLE)
         for m in re.findall(r"prepare\(\s*[`\"]([\s\S]*?)[`\"]\s*,?\s*\)", JS) if not m.startswith("CREATE")]
ok(not any("${" in s for s in stmts), "no unexpanded template left in any statement")
n_prepare = JS.count(".prepare(") - 1          # minus the DDL loop's `db.prepare(sql)`
ok(len(stmts) == n_prepare, f"every .prepare( call extracted ({len(stmts)} of {n_prepare})")
for sql in stmts:
    try:
        n_q = len(re.findall(r"\?(?!\d)", sql))
        n_num = max([int(x) for x in re.findall(r"\?(\d+)", sql)] or [0])
        args = ["x"] * (n_num or n_q)
        db.execute(sql, args)
        ok(True, squash(sql)[:90])
    except sqlite3.IntegrityError:
        ok(True, squash(sql)[:90] + " (compiled; dummy values hit a CHECK, as they should)")
    except sqlite3.Error as e:
        ok(False, f"{squash(sql)[:90]} -> {e}")
db.rollback()
db.execute("DELETE FROM team_members")
db.execute("DELETE FROM team_invites")


def stmt(prefix):
    for s in stmts:
        if squash(s).startswith(prefix):
            return s
    raise AssertionError(f"no statement starting {prefix!r}")


print("3. The statements the rules lean on behave as the rules need")
claim = stmt("UPDATE team_invites SET uses = uses + 1")
db.execute("INSERT INTO team_invites (id, token_hash, state, created_by, created_at, expires_at, max_uses, uses) "
           "VALUES ('i1', 'h1', 'PA', 'o', 0, 1000, 2, 0)")
spent = [db.execute(claim, ("PA", "e", "h1", 500)).rowcount for _ in range(3)]
ok(spent == [1, 1, 0], f"a 2-use link is claimed exactly twice ({spent})")
ok(db.execute(claim, ("PA", "e", "h1", 2000)).rowcount == 0, "an expired link claims nothing")
ok(db.execute(claim, ("VA", "e", "h1", 500)).rowcount == 0, "another state's link claims nothing")
ok(db.execute("SELECT uses FROM team_invites WHERE id='i1'").fetchone()[0] == 2, "uses never pass max_uses")

upsert = stmt("INSERT INTO team_members")
# requestToJoin: pending, with a note
db.execute(upsert, ("PA", "eve@x.org", "member", "pending", "Eve", "Pittsburgh", "request", 10, 10, "eve@x.org"))
# decideRequest: approve -- name/note/requested_at passed as NULL must be KEPT
db.execute(upsert, ("PA", "eve@x.org", "member", "active", None, None, "request", None, 20, "o@x.org"))
row = db.execute("SELECT status, name, note, requested_at, updated_by FROM team_members WHERE email='eve@x.org'").fetchone()
ok(row == ("active", "Eve", "Pittsburgh", 10, "o@x.org"), f"approving keeps the request's name and note ({row})")
try:
    db.execute(upsert, ("PA", "z@x.org", "boss", "active", None, None, "added", None, 1, "o"))
    ok(False, "a role outside member/admin is refused by the schema")
except sqlite3.IntegrityError:
    ok(True, "a role outside member/admin is refused by the schema")
try:
    db.execute(upsert, ("Pennsylvania", "z@x.org", "member", "active", None, None, "added", None, 1, "o"))
    ok(False, "a state that is not two letters is refused by the schema")
except sqlite3.IntegrityError:
    ok(True, "a state that is not two letters is refused by the schema")

print("4. The invite join is one transaction: membership, audit and the spent use commit together or not at all")
join_member = stmt("INSERT INTO team_members (state, email, role, status, name, note, via, requested_at, updated_at, updated_by) SELECT")
join_audit = stmt("INSERT INTO team_audit (state, at, actor, action, target, detail) SELECT")
db.execute("INSERT INTO team_invites (id, token_hash, state, created_by, created_at, expires_at, max_uses, uses) "
           "VALUES ('i2', 'h2', 'PA', 'o', 0, 1000, 1, 0)")
db.commit()


def join(email, now, fail_claim=False):
    """What D1 batch() does: the three statements in one transaction, rolled back whole on any error."""
    args = ("PA", email, "h2", now)
    try:
        with db:
            db.execute(join_member, args)
            db.execute(join_audit, args)
            if fail_claim:
                raise sqlite3.OperationalError("injected failure on the claim")
            return db.execute(claim, args).rowcount
    except sqlite3.OperationalError:
        return None


members = lambda: db.execute("SELECT email, status, via FROM team_members WHERE email LIKE '%@j.org' ORDER BY email").fetchall()
audits = lambda: db.execute("SELECT COUNT(*) FROM team_audit WHERE action='join_invite'").fetchone()[0]
uses2 = lambda: db.execute("SELECT uses FROM team_invites WHERE id='i2'").fetchone()[0]
ok(join("a@j.org", 500, fail_claim=True) is None and members() == [] and audits() == 0 and uses2() == 0,
   "a failure inside the transaction leaves no member, no audit row, no spent use")
ok(join("a@j.org", 500) == 1 and members() == [("a@j.org", "active", "invite")] and audits() == 1 and uses2() == 1,
   "a good join adds the member, one audit row, one use")
ok(join("b@j.org", 500) == 0 and members() == [("a@j.org", "active", "invite")] and audits() == 1 and uses2() == 1,
   "a used-up link adds nobody and writes no audit row")
ok(join("c@j.org", 2000) == 0 and len(members()) == 1, "an expired link adds nobody")
db.execute("INSERT INTO team_members VALUES ('PA','d@j.org','admin','removed','Dee','n','added',NULL,1,'o')")
db.execute("UPDATE team_invites SET max_uses = 5 WHERE id='i2'")
db.execute("INSERT INTO team_audit (state, at, actor, action, target) VALUES ('PA', 5, 'o', 'member_remove', 'd@j.org')")
ok(join("d@j.org", 500) == 0, "a removed person cannot rejoin with a link made before the removal")
db.execute("UPDATE team_invites SET created_at = 6 WHERE id='i2'")
ok(join("d@j.org", 500) == 1, "a removed person can rejoin with a link made after it")
row = db.execute("SELECT role, status, name FROM team_members WHERE email='d@j.org'").fetchone()
ok(row == ("member", "active", "Dee"), f"…as a plain member, keeping their name ({row})")
# Gemini (#305): users.email is written by sign-in, not by us -- the roster join must not lose a profile on case.
db.execute("INSERT INTO users (email, display_name, district_house, created_at) VALUES ('A@J.org', 'Ana', '7', 'x')")
roster = stmt("SELECT m.email, m.role")
got = [(r[0], r[9], r[10]) for r in db.execute(roster, ("PA",)).fetchall() if r[0] == "a@j.org"]
ok(got == [("a@j.org", "Ana", "7")], f"the roster finds a profile whose email differs only in case, once ({got})")

print()
if FAILURES:
    print(f"❌ {len(FAILURES)} failure(s):")
    for f in FAILURES:
        print(f"  - {f}")
    sys.exit(1)
print(f"ALL {_checks} team SQL tests passed")
