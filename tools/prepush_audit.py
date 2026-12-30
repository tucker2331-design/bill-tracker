#!/usr/bin/env python3
"""Machine-executable half of the 21-point pre-push audit (Fable B-3).

Prose rules fire only when the model THINKS to apply them — PR #189 (Fable's own) shipped an
output-affecting change with no WORKER_OUTPUT_LOGIC_VERSION bump; a bot caught it a PR later
(assumptions_audit #96). This script mechanically enforces the checkable subset against a diff, so the
miss fails CI without any bot. Stdlib-only EXCEPT the pyflakes undefined-name gate (audit #105), which
is required only when the diff touches .py files (structural_tests.yml installs it).

Usage:
  python3 tools/prepush_audit.py                       # diff origin/main...HEAD (the PR)
  python3 tools/prepush_audit.py --base origin/main    # explicit base
  python3 tools/prepush_audit.py --cached              # staged changes (pre-commit)
  python3 tools/prepush_audit.py --range A..B          # an arbitrary range (used by the self-test)

Exit non-zero if any hard check FAILs. WARN/reminder lines never fail the build — they print the
judgment-only points (the human still owns those). Full text: docs/workflow/three_phase_protocol.md.
"""
import argparse
import os
import re
import subprocess
import sys

# --- check 1: output-VALUE-affecting functions require a WORKER_OUTPUT_LOGIC_VERSION bump (audit #96) -----
# The curated set of functions/identifiers that compute Sheet1 CELL VALUES (not gating/alerting/archiving).
# A diff whose calendar_worker.py / structural_router.py hunks touch any of these MUST also change
# WORKER_OUTPUT_LOGIC_VERSION — otherwise the incremental-STM / Stage-2 cache serves pre-change rows because
# the inputs are byte-identical. Deliberately EXCLUDES gating/cadence/archive/auth (they don't change output
# values), so cadence/session-follow/rollover PRs are NOT flagged. Keep this list current when a new
# output-producing function is added (that addition is itself an output-affecting change → bump anyway).
OUTPUT_VALUE_ANCHORS = (
    "_append_event", "run_sequential_turing_machine", "_STM_EVENT_KEY_FIELDS",
    "build_time_graph", "_resolve_one_day", "parse_24h_time", "_committee_parent",
    "_build_standing_schedule_maps", "_derive_standing_committee_time", "_parse_relative_offset_minutes",
    "_is_relative_time_text", "_plausible_meeting_time", "find_api_schedule_match",
    "_agenda_fetch_target", "extract_rogue_agenda",
    "_resolve_via_legislation_event_api", "resolve_committee_from_refid",
    "classify_action", "route_event", "_route_for_row",
)
OUTPUT_FILES = ("calendar_worker.py", "structural_router.py")
VERSION_TOKEN = "WORKER_OUTPUT_LOGIC_VERSION"

# --- check 4: forbidden silent-fallback / source-miss patterns in worker files (audit points 6/9) ---------
# An ADDED line containing one of these, in a worker file, without an adjacent `# audited:` tag, FAILs.
FORBIDDEN_ADDED = (
    ("except: pass", "bare except: pass — categorize + route, never swallow (Standard #4)"),
    ("except:pass", "bare except:pass — categorize + route, never swallow (Standard #4)"),
    ('"Time TBA"', '"Time TBA" literal — must carry a visible tag/counter (source-miss visibility)'),
    ('"Journal Entry"', '"Journal Entry" literal — must carry a visible tag/counter (source-miss visibility)'),
    ('"Ledger Updates"', '"Ledger Updates" literal — must carry a visible tag/counter'),
)
WORKER_FILES = ("calendar_worker.py", "bill_tracker.py", "backend_worker.py", "structural_router.py")
AUDIT_TAG = "# audited:"

# The diff-identical backup pair (audit point 4).
RAY2 = "pages/ray2.py"
XRAY_BACKUP = "calendar_xray.py"


def _run(args):
    return subprocess.run(args, capture_output=True, text=True).stdout


def _get_diff(ns):
    if ns.range:
        return _run(["git", "diff", ns.range])
    if ns.cached:
        return _run(["git", "diff", "--cached"])
    return _run(["git", "diff", f"{ns.base}...HEAD"])


class FileDiff:
    __slots__ = ("path", "hunks", "added", "removed")

    def __init__(self, path):
        self.path = path
        self.hunks = []    # (context_text, [added_lines_in_hunk])
        self.added = []    # all added lines (without the leading '+')
        self.removed = []


def _parse(diff_text):
    files, cur, cur_hunk_added = {}, None, None
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            # "diff --git a/PATH b/PATH" — take the b/ path
            parts = line.split(" b/")
            path = parts[-1].strip() if len(parts) > 1 else line.split()[-1]
            cur = files.setdefault(path, FileDiff(path))
            cur_hunk_added = None
        elif line.startswith("@@") and cur is not None:
            ctx = line.split("@@")[-1].strip()   # the trailing "def foo(...)" context git includes
            cur_hunk_added = []
            cur.hunks.append((ctx, cur_hunk_added))
        elif cur is not None and line.startswith("+") and not line.startswith("+++"):
            body = line[1:]
            cur.added.append(body)
            if cur_hunk_added is not None:
                cur_hunk_added.append(body)
        elif cur is not None and line.startswith("-") and not line.startswith("---"):
            cur.removed.append(line[1:])
    return files


def _basename(path):
    return path.rsplit("/", 1)[-1]


def check_version_bump(files, fails):
    touched = []
    version_bumped = any(VERSION_TOKEN in ln for fd in files.values() for ln in fd.added)
    for fd in files.values():
        if _basename(fd.path) not in OUTPUT_FILES:
            continue
        for ctx, added in fd.hunks:
            blob = ctx + "\n" + "\n".join(added)
            hit = [a for a in OUTPUT_VALUE_ANCHORS if a in blob]
            if hit:
                touched.append((fd.path, sorted(set(hit))))
    if touched and not version_bumped:
        detail = "; ".join(f"{p} → {', '.join(a)}" for p, a in touched)
        fails.append(f"[1] output-VALUE-affecting change with NO {VERSION_TOKEN} bump (audit #96): {detail}")
    return bool(touched), version_bumped


def check_ray2_backup(files, fails):
    if any(_basename(fd.path) == RAY2 or fd.path == RAY2 for fd in files.values()):
        # compare the two files in the working tree; they MUST be diff-identical (audit point 4)
        out = subprocess.run(["git", "diff", "--no-index", "--", RAY2, XRAY_BACKUP],
                             capture_output=True, text=True)
        if out.returncode != 0 and out.stdout.strip():
            fails.append(f"[4] {RAY2} changed but {XRAY_BACKUP} (its diff-identical backup) DIFFERS — "
                         f"mirror the change into {XRAY_BACKUP}.")


def check_half_merged(fails):
    """No tracked file may still hold the lines git writes when two versions clash (PR 426: one reached a pull request)."""
    out = subprocess.run(["git", "grep", "-nIE", "^(<{7}|>{7}|[|]{7}) "], capture_output=True)
    if out.returncode not in (0, 1):      # 1 = none found
        fails.append(f"could not look for half-merged files: {os.fsdecode(out.stderr).strip()[:200]}")
    for ln in os.fsdecode(out.stdout).splitlines():
        fails.append(f"half-merged file, both versions are still in it: {ln[:120]}")


def check_forbidden(files, fails):
    for fd in files.values():
        if _basename(fd.path) not in WORKER_FILES:
            continue
        for ctx, added in fd.hunks:
            for ln in added:
                if AUDIT_TAG in ln:
                    continue
                low = ln.replace(" ", "")
                for needle, why in FORBIDDEN_ADDED:
                    if needle.replace(" ", "") in low:
                        fails.append(f"[6/9] {fd.path}: added `{ln.strip()[:70]}` — {why}. "
                                     f"Tag the line `{AUDIT_TAG} <reason>` if intentional.")


def warns(files):
    out = []
    # check 5: a changed regex/pattern list → verb-forms reminder (judgment; only remind)
    for fd in files.values():
        for ln in fd.added + fd.removed:
            if "_RE" in ln and "re.compile" in ln:
                out.append(f"[5] {fd.path}: a `_RE` pattern changed — re-verify ALL verb conjugations "
                           f"(base/past/present/plural) for every keyword (audit point 1).")
                break
    # check 2: a new dict key near _append_event / master_events (fuzzy → remind, don't fail)
    for fd in files.values():
        if _basename(fd.path) in OUTPUT_FILES:
            for ctx, added in fd.hunks:
                if "_append_event" in ctx or "master_events" in ctx:
                    if any(":" in a and ("'" in a or '"' in a) for a in added):
                        out.append(f"[2] {fd.path}: a row/event dict near _append_event changed — if a NEW "
                                   f"output column/key was added, add it to _STM_EVENT_KEY_FIELDS + the "
                                   f"architecture schema table (audit #96).")
                        break
    return out


JUDGMENT_CHECKLIST = """\
Questions the script can't answer. Answer each one that fits the change (full text and the bug behind each:
docs/workflow/three_phase_protocol.md):
  #1  Word lists: a changed keyword list covers every verb form (refer, refers, referred, referring)?
  #2  Function order: every new function defined before it is called, at the top level, not inside an if/try/loop?
  #3  Old names and version numbers: searched docs/ for any this change makes wrong?
  #5  Structure: still matches docs/architecture/calendar_pipeline.md, or the page is updated?
  #7  Category lists: nothing sits in two of NOISE/EVENT/MEETING/ADMIN/FLOOR by accident?
  #8  Imports: a new import used by pages/*.py also works from inside pages/ (cd pages && python -c "import x")?
  #9  Missing values: every fallback text, bare continue or caught error has a visible tag, alert or counter beside it?
 #10  Shadowed names: no local import or assignment reuses a module-level name that the function reads earlier?
 #11  Recovery: anything the system needs to recover runs even when the check above it is stuck?
 #12  Fallbacks: is the first choice still the one that works? A warning on every run for a day is a bug.
 #13  Removed code: every variable set only on the removed path is set elsewhere or no longer read?
 #14  Limits: every fixed alarm threshold still right for how the system behaves after this change?
 #15  Defaults: can the value used on failure also be a real value? If so, record "missing" separately.
  +   Calendar output: if this changes what a calendar row says (word lists included), is
      WORKER_OUTPUT_LOGIC_VERSION raised? Without it the job keeps serving the old rows.
  +   Callers: a changed column, signature, setting or way of writing a value is updated everywhere it is used or compared?
  +   States: anything here true only for one state that belongs in that state's settings?
  +   Missing identity, setting or empty result: refused, never treated as valid?
  +   Quieter alarm: if this accepts, delays or narrows a signal, which REAL failure looks the same, and where is the test that
      plants it and sees it ring? "Usually harmless" is not an answer.
  +   Kept data: anything kept until the next good read says which session it is from (assumptions_audit #223, #224)?"""


def check_undefined_names(files, fails):
    """Point 17 (audit #105) — pyflakes 'undefined name' gate on changed worker .py files.

    An UnboundLocalError (a name referenced before its later assignment in the same function) is
    invisible to py_compile and to golden tests that never execute the enclosing loop — it shipped
    THREE times as the meeting_unsourced 0→66 regression, wearing an 'LIS API failed' costume from a
    broad except. `python3 -m pyflakes` flags it statically as `undefined name 'X'`. Only that message
    class fails (unused-import / f-string chatter stays advisory noise we ignore); only .py files in
    the diff are scanned, so doc-only pushes never need pyflakes installed. Fail-closed: if a worker
    .py changed and pyflakes is missing, the audit FAILS with the install command — a gate that can be
    absent silently is not a gate."""
    changed_py = [fd.path for fd in files.values()
                  if fd.path.endswith(".py") and os.path.isfile(fd.path)]
    if not changed_py:
        return
    try:
        import pyflakes  # noqa: F401 — presence check only; we shell out for clean per-file output
    except ImportError:
        fails.append("[17] pyflakes is not installed but the diff touches .py files — the undefined-name "
                     "gate (audit #105) cannot run. Install it: python3 -m pip install pyflakes")
        return
    # "./"-prefix any path starting with "-" so it can't parse as a CLI flag (paths come from the
    # PR diff, which an external contributor controls — CodeRabbit #214).
    safe_paths = [p if not p.startswith("-") else os.path.join(".", p) for p in changed_py]
    r = subprocess.run([sys.executable, "-m", "pyflakes", *safe_paths],
                       capture_output=True, text=True)
    # Match the QUOTED form `undefined name 'x'` — the bare substring also matches pyflakes' F403
    # wording ("unable to detect undefined names"), which would fail pushes on any star-import
    # (CodeRabbit #214). Wording is pinned by pyflakes==3.4.0 in structural_tests.yml.
    hits = [ln for ln in r.stdout.splitlines()
            if "undefined name '" in ln or "referenced before assignment" in ln]
    for h in hits:
        fails.append(f"[17] pyflakes: {h} — a runtime NameError/UnboundLocalError waiting in a code "
                     f"path py_compile can't see (audit #105).")


def check_open_loops(fails):
    """Point 16 — unfinished work must be reachable from the to-do (tools/open_loops.py).

    Runs on EVERY push, not only when docs change: the failure mode is a residual that quietly stops
    being linked, and a diff-scoped check would never see the page that dropped the link. Delegates to
    open_loops.py so the invariant has exactly one implementation."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "open_loops.py")
    if not os.path.isfile(tool):
        fails.append("tools/open_loops.py is missing — the stranded-work invariant is unenforced.")
        return
    try:
        r = subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        # A filesystem stall shouldn't hang the whole CI job — fail fast with a clear reason (CodeRabbit).
        fails.append("open_loops: tools/open_loops.py did not finish within 30s (filesystem stall?).")
        return
    if r.returncode != 0:
        detail = "\n      ".join(line for line in r.stdout.splitlines() if line.strip().startswith("✗"))
        fails.append("open_loops: a page declares unfinished work that current_status.md never links.\n"
                     f"      {detail or r.stdout.strip() or r.stderr.strip()}")


def check_secrets(fails, rev_range=None):
    """Point 18 — no live credential in any tracked file, NOR in any commit this push introduces
    (tools/secret_scan.py). Repo-wide on every push: the repo is going private (docs/ideas/going_private.md) and
    GitHub's free secret scanning covers only public repos. A token added and removed inside one push stays in
    history, so the commits in the range are scanned too (Codex #278)."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secret_scan.py")
    if not os.path.isfile(tool):
        fails.append("tools/secret_scan.py is missing — committed credentials are unchecked.")
        return
    cmd = [sys.executable, tool] + (["--commits", rev_range] if rev_range else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        fails.append("secret_scan: tools/secret_scan.py did not finish within 120s.")
        return
    if r.returncode != 0:
        hits = [line for line in r.stdout.splitlines() if line.strip().startswith("✗")]
        if hits:
            fails.append("secret_scan: what looks like a live credential is committed. Rotate it, then remove it.\n"
                         "      " + "\n      ".join(hits))
        else:   # the scanner itself failed (bad range, git error, crash): say so, never claim a credential (Gemini #278)
            fails.append(f"secret_scan: tools/secret_scan.py failed to run (exit {r.returncode}).\n"
                         f"      {(r.stderr or r.stdout).strip()[-600:]}")

def check_workflow_permissions(fails):
    """Point 19 — every GitHub workflow declares what its token may do (tools/workflow_permissions.py).
    Repo-wide on every push: the going-private checklist sets the repo's default token to Read
    (docs/ideas/going_private.md §C), and a workflow that inherits the default would change behaviour with no diff."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workflow_permissions.py")
    if not os.path.isfile(tool):
        fails.append("tools/workflow_permissions.py is missing — workflow token rights are unchecked.")
        return
    try:
        r = subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        fails.append("workflow_permissions: tools/workflow_permissions.py did not finish within 30s.")
        return
    if r.returncode == 1:
        hits = [line.strip() for line in r.stdout.splitlines() if line.strip().startswith("✗")]
        fails.append("[19] a workflow does not declare its token rights (add a `permissions:` block naming only "
                     "what it needs):\n      " + "\n      ".join(hits))
    elif r.returncode != 0:
        fails.append(f"workflow_permissions: tools/workflow_permissions.py failed to run (exit {r.returncode}).\n"
                     f"      {(r.stderr or r.stdout).strip()[-600:]}")


def check_pinned_installs(fails, root=None):
    """Every package a workflow installs has a fixed version (constraints.txt), so someone else's release can't break a
    job overnight. Allowed besides: an exact == in the line, or a requirements file."""
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        with open(os.path.join(root, "constraints.txt"), encoding="utf-8") as f:
            pinned = {ln.split("==")[0].strip().lower().replace("_", "-") for ln in f if "==" in ln and ln[0] != "#"}
    except OSError as e:
        fails.append(f"constraints.txt is unreadable ({type(e).__name__}): job package versions are not fixed.")
        return
    folder = os.path.join(root, ".github", "workflows")
    for name in sorted(os.listdir(folder)):
        if not name.endswith((".yml", ".yaml")) or name == "code_scan.yml":   # its scanners only judge a pull request
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                m = re.search(r"pip install (.*)", line.split(" #")[0])
                if line.lstrip().startswith("#") or not m or "--upgrade pip" in line or " -r " in line:
                    continue
                words = m.group(1).replace("-c constraints.txt", "").split()
                loose = [w for w in words if not w.startswith("-") and "==" not in w
                         and ("-c constraints.txt" not in line or w.lower().replace("_", "-") not in pinned)]
                if loose:
                    fails.append(f".github/workflows/{name}:{n} installs without a fixed version: {', '.join(loose)}. "
                                 f"Use `pip install -c constraints.txt ...` and pin it there.")


def check_workflow_names(fails):
    """Point 20 — every GitHub workflow title follows `<Where> · <What> · <Kind>` (tools/workflow_names.py), and every
    `workflow_run` trigger names a title that exists. Repo-wide on every push: a rename that missed a title-keyed
    trigger silently stops the job it starts, and a new state's jobs must get standard names by default
    (docs/ideas/naming_standardization.md)."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workflow_names.py")
    if not os.path.isfile(tool):
        fails.append("tools/workflow_names.py is missing — workflow names are unchecked.")
        return
    try:
        r = subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        fails.append("workflow_names: tools/workflow_names.py did not finish within 30s.")
        return
    if r.returncode == 1:
        hits = [line.strip() for line in r.stdout.splitlines() if line.strip().startswith("✗")]
        # never an empty reason: no marked line means the whole output is the reason (gemini_review_patterns #64)
        fails.append("[20] a workflow name breaks the naming schema (docs/ideas/naming_standardization.md):\n      "
                     + ("\n      ".join(hits) if hits else (r.stdout + r.stderr).strip()[-600:]))
    elif r.returncode != 0:
        fails.append(f"workflow_names: tools/workflow_names.py failed to run (exit {r.returncode}).\n"
                     f"      {(r.stderr or r.stdout).strip()[-600:]}")


def check_source_register(fails):
    """Point 21 — every outside source the pipelines read is in states/source_register.json with what the shared code
    assumes about it, and the check that would notice when that breaks (or a plain "nothing checks this yet").
    Repo-wide on every push: LIS's HISTORY.CSV froze for 4.5 months because "the history file keeps up" was an
    assumption no check owned (audit #181; docs/architecture/state_source_register.md)."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "source_register.py")
    if not os.path.isfile(tool):
        fails.append("tools/source_register.py is missing — outside sources are unregistered.")
        return
    try:
        r = subprocess.run([sys.executable, tool], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        fails.append("source_register: tools/source_register.py did not finish within 60s.")
        return
    if r.returncode == 1:
        hits = [line.strip() for line in r.stdout.splitlines() if line.strip().startswith("✗")]
        fails.append("[21] an outside source is not registered with its assumptions (states/source_register.json):\n      "
                     + ("\n      ".join(hits) if hits else (r.stdout + r.stderr).strip()[-600:]))
    elif r.returncode != 0:
        fails.append(f"source_register: tools/source_register.py failed to run (exit {r.returncode}).\n"
                     f"      {(r.stderr or r.stdout).strip()[-600:]}")


def check_generated_lists(fails):
    """The bug counts, the list of parts tuned per state, and sessions typed into a job (one tool each; owner 2026-12-28).
    On every push: a bug nobody labelled and a year nobody will remember are both invisible later."""
    here = os.path.dirname(os.path.abspath(__file__))
    for tool in ("bug_trends.py", "shared_and_tuned.py", "typed_sessions.py"):
        try:
            r = subprocess.run([sys.executable, os.path.join(here, tool), "--check"], capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            fails.append(f"tools/{tool} did not finish within 30s (filesystem stall?).")
            continue
        if r.returncode != 0:
            fails.append(f"tools/{tool}: " + ((r.stdout.strip() or r.stderr.strip()[-600:]).replace("\n", "\n      ")))


def check_caselaw_index(fails):
    """Point B-2 — an audit entry must actually reach the generated `## Index`.

    WHY: CLAUDE.md already requires re-running reindex_caselaw.py after adding an entry, but that was
    discipline, not enforcement — and the script itself used to skip a malformed header silently. Entries
    #106 and #107 were written as `## #106 — Title` instead of `## 106. Title`, were dropped from the Index,
    and the script reported `unchanged … (105 entries indexed)`. An entry missing from the Index is invisible
    to the "have we seen this failure before?" grep that these files exist for — the lesson is written down
    and still lost.

    Runs on EVERY push, not diff-scoped: a malformed entry committed earlier stays broken until something
    looks, and this costs one subprocess. Delegates to reindex_caselaw.py so the invariant has exactly one
    implementation (same pattern as check_open_loops)."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reindex_caselaw.py")
    if not os.path.isfile(tool):
        fails.append("tools/reindex_caselaw.py is missing — the case-law index invariant is unenforced.")
        return
    try:
        # --check: report only. The audit must never repair what it is auditing — regenerating a stale
        # index here would let "I forgot to re-run it" pass CI silently.
        r = subprocess.run([sys.executable, tool, "--check"], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        fails.append("caselaw_index: tools/reindex_caselaw.py did not finish within 30s (filesystem stall?).")
        return
    if r.returncode != 0:
        detail = "\n      ".join(line.strip() for line in r.stdout.splitlines() if line.strip().startswith("•"))
        fails.append("caselaw_index: an audit entry will never reach the Index (header must be `## N. Lesson`).\n"
                     f"      {detail or r.stdout.strip() or r.stderr.strip()}")


# CLAUDE.md forbids itself from carrying a worker cadence ("do NOT hardcode a worker interval here — it
# drifts"). These catch a claim sneaking back in: a bare cron expression, or prose asserting an interval for
# a worker/cycle/cron. Deliberately narrow — "every action", "every state", "every cycle" must NOT match, or
# the check would fire on ordinary English and get muted, which is worse than not having it.
_CLAUDE_CRON_RE = re.compile(r"`?\*/\d+\s+[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+\s+[\d*/,-]+`?")
_CLAUDE_CADENCE_RE = re.compile(
    r"every\s+~?\d+\s*(?:min(?:ute)?s?|h(?:ours?|rs?)?)\b"      # "every 15 min", "every 3 hours"
    r"|\b\d+\s*(?:min(?:ute)?|h(?:our)?)\s*(?:cron|cadence|interval)\b"   # "6h cron"
    r"|\b(?:cron|cadence|interval)\s*(?:of|:)?\s*~?\d+\s*(?:min|h)\b",
    re.I)


def check_brain(fails, ns):
    """The brain stays findable, and every job files what it learned (tools/brain.py; one implementation).

    Runs on every push: a page nobody lists and a job that files nothing are both invisible later."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import brain
    fails += [f"[brain] {b}" for b in brain.check()]
    try:
        fails += [f"[filing] {b}" for b in brain.receipt_for(ns.base, ns.cached, ns.range)]
    except SystemExit as e:
        fails.append(f"[filing] could not read this job's changes: {e}")


RULE_FILES = re.compile(r"^(CLAUDE\.md|REVIEW\.md|\.claude/skills/.+\.md)$")
OWNER_QUOTE = re.compile(r"[\"“][^\"”]{2,}[\"”][^|]*\d{4}-\d\d-\d\d")


def check_owner_rules(files, fails):
    """Only the owner makes a standing rule (owner 2026-12-25, after METR found agents inventing and spreading rules).

    An instruction file that gets longer needs a register row quoting the owner, with the date. Length is counted in words
    so that a rule tucked into an existing line counts too; rewording and trimming pass. LIMIT: it can see that a quote is
    there, not that the owner said it. The row is what lets a person check."""
    grew = [p for p, d in files.items() if RULE_FILES.match(p)
            and len(" ".join(d.added).split()) > len(" ".join(d.removed).split())]
    row = files.get("docs/workflow/rules_register.md")
    if grew and not any(x.startswith("|") and OWNER_QUOTE.search(x) for x in (row.added if row else [])):
        fails.append(f"[owner rules] {', '.join(sorted(grew))} got longer, but docs/workflow/rules_register.md has no new row "
                     'quoting the owner, like: "their words" (YYYY-MM-DD). If they didn\'t ask for it, suggest it to them '
                     "instead. If you only reworded, make it no longer than it was.")


def check_claude_md_cadence(fails):
    """Point B-4 (mechanical half) — CLAUDE.md must not re-acquire a hardcoded worker cadence.

    WHY: CLAUDE.md is read FIRST every session, so a stale fact there installs a false prior before anything
    else is read. It once claimed "every 15min" while the calendar worker was on 3h and the bill worker on
    6h. The prose fix was made in 2026-07-07; this is the guard that keeps it fixed, because the same drift
    will otherwise return the next time someone documents a schedule in the most convenient place.

    Runs on EVERY push (not diff-scoped): the regression is a line being ADDED to a file that may not
    otherwise be in the diff, and the file is small enough that scanning it always is free.
    The authoritative per-job cadence ledger is docs/knowledge/lis_api_safety.md.
    """
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "CLAUDE.md")
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError as e:
        fails.append(f"CLAUDE.md could not be read for the cadence-drift check ({e}).")
        return
    hits = []
    for i, line in enumerate(lines, 1):
        # The rule's own statement names the thing it forbids; don't flag the prohibition itself.
        if "do NOT hardcode" in line or "cadence ledger" in line:
            continue
        if _CLAUDE_CRON_RE.search(line) or _CLAUDE_CADENCE_RE.search(line):
            hits.append(f"line {i}: {line.strip()[:100]}")
    if hits:
        fails.append("CLAUDE.md has re-acquired a hardcoded cadence/interval (it drifts, and it is read "
                     "FIRST every session — keep it in docs/knowledge/lis_api_safety.md instead):\n      "
                     + "\n      ".join(hits))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--cached", action="store_true")
    ap.add_argument("--range", default=None)
    ns = ap.parse_args()

    diff = _get_diff(ns)
    files = _parse(diff) if diff.strip() else {}

    fails = []
    # DIFF-SCOPED checks — they inspect what changed, so an empty diff genuinely has nothing to say.
    output_change, bumped = check_version_bump(files, fails)
    check_ray2_backup(files, fails)
    check_forbidden(files, fails)
    check_undefined_names(files, fails)
    check_owner_rules(files, fails)
    # REPO-WIDE checks — these must run even when the diff is EMPTY. They each document themselves as
    # running on every push, and they did not: the default base is `origin/main...HEAD`, so a tree whose
    # commits are already pushed produced an empty diff and the old early-return skipped all three. The
    # failure modes they exist for (a page that stopped being linked, an entry that never reached the
    # Index) are states of the repo, not lines in a diff — they are exactly the things a diff cannot see.
    check_half_merged(fails)
    check_open_loops(fails)
    # The commits this audit covers: the same range the diff uses (none for --cached, which is not yet a commit).
    check_secrets(fails, ns.range or (None if ns.cached else f"{ns.base}..HEAD"))
    check_workflow_permissions(fails)
    check_pinned_installs(fails)
    check_workflow_names(fails)
    check_source_register(fails)
    check_caselaw_index(fails)
    check_generated_lists(fails)
    check_claude_md_cadence(fails)
    check_brain(fails, ns)
    warn_lines = warns(files)

    print(f"prepush_audit: {len(files)} file(s) in diff; "
          f"output-value change={'yes' if output_change else 'no'}, {VERSION_TOKEN} bumped={'yes' if bumped else 'no'}.")
    for w in warn_lines:
        print("  ⚠️  WARN " + w)
    print(JUDGMENT_CHECKLIST)

    if fails:
        print("\n❌ pre-push audit FAILED:")
        for f in fails:
            print("  • " + f)
        return 1
    print("\n✅ pre-push audit: mechanical checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
# Practice line for the merge lock; never to be merged.
