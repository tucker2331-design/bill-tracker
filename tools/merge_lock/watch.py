#!/usr/bin/env python3
"""After every change to main: did each one really pass the lock, and is the lock still on? Judges each merged pull request again from the
facts, not from the check it carried, so a forged or switched-off lock is noticed at the next merge.

  python3 tools/merge_lock/watch.py <main before> <main after>      exit 1 when something got past; writes the message to $SAY"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gather as G  # noqa: E402
import rules  # noqa: E402


def still_on(got: list[dict]) -> list[str]:
    """What GitHub itself enforces on main right now, against what must be there."""
    need = {c["context"] for r in got if r["type"] == "required_status_checks" for c in r["parameters"]["required_status_checks"]
            if c.get("integration_id") == 15368}           # GitHub's own runner, so no other app can give the pass
    want = [*rules.REQUIRED, *(["merge-lock"] if rules.ON else [])]
    out = [f"GitHub no longer requires {x} before a merge" for x in want if x not in need]
    kinds = {r["type"] for r in got}
    return out + [f"GitHub no longer blocks {what} main" for t, what in (("deletion", "deleting"), ("non_fast_forward", "rewriting")) if t not in kinds]


def landed(before: str, after: str) -> list[str]:
    out = []
    for sha in G.run("git", "rev-list", "--first-parent", "--reverse", after, f"^{before}").split():
        prs = [p["number"] for p in G.api(f"commits/{sha}/pulls") if p.get("merged_at") and p["base"]["ref"] == "main"]
        if not prs:
            out.append(f"commit {sha[:7]} reached main with no pull request")
            continue
        try:
            v = rules.decide(G.gather(prs[0], before=f"{sha}^1"))
        except Exception as e:  # noqa: BLE001  can't tell is said, never taken as fine
            v = {"no": [f"it could not be checked ({type(e).__name__}: {str(e)[:120]})"], "ask": [], "wait": []}
        why = v["no"] + [f"no yes from the owner: {x}" for x in v["ask"]] + v["wait"]
        if why:
            out.append(f"pull request {prs[0]} merged without passing: " + "; ".join(why[:3]) + (f"; and {len(why) - 3} more" if len(why) > 3 else ""))
    return out


def main(argv: list[str]) -> int:
    bad, past = still_on(json.loads(G.run("gh", "api", f"repos/{G.REPO}/rules/branches/main"))), landed(*argv)
    if rules.ON:
        bad += past
    else:
        print("\n".join(["The lock is not switched on yet, so this is only noted:", *past]))
    for b in bad:
        print(f"::error::[CRITICAL/DATA_ANOMALY] [merge_lock] {b}")
    if bad and os.environ.get("SAY"):
        with open(os.environ["SAY"], "w", encoding="utf-8") as fh:
            fh.write("CRITICAL [MERGE_LOCK/DATA_ANOMALY] A change got past the merge lock. " + ". ".join(bad))
    print(f"{len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
