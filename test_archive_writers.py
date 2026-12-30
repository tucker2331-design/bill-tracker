#!/usr/bin/env python3
"""No job we haven't read can write to the saved sessions. Every job signs in as the same Google user, so the lock on a saved tab can't stop one
of ours: what stops it is that only the files below know the archive workbook at all. A new one is read by a person, then added here with
what it does to a saved tab. Needs nothing installed, so it runs on every pull request (structural_tests.yml)."""
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
MAY = {
    "session_copy.py": "makes copies; writes again only one that fails its own fingerprint",
    "calendar_worker.py": "at a new session, writes Session_<code>; a better copy is never replaced (its quality gate)",
    "tools/session_archive/archive.py": "by hand only",
    "tools/session_archive/registry.py": "names the first archive workbook; opens nothing",
    "tools/session_archive/restore_revision.py": "by hand only; renames, never deletes",
    "tools/session_archive/saved_tabs.py": "by itself only reads it; `mend`, by hand, puts a damaged tab back",
    "tools/session_archive/outside_copy.py": "reads it, with reading rights only",
    "tools/session_archive/compact_archive.py": "every month; takes off columns it has checked are empty",
    "tools/verification/sustainability_audit.py": "reads sizes",
}


def names_it(text, ident):
    return ident in text or re.search(r"\b(?:SESSION_)?ARCHIVE_(?:SPREADSHEET_)?ID\b", text) is not None


with open(os.path.join(ROOT, "session_copy.py"), encoding="utf-8") as f:
    IDENT = re.search(r'^ARCHIVE_ID = "([\w-]{30,})"', f.read(), re.M)[1]
found = set()
for folder, dirs, files in os.walk(ROOT):
    dirs[:] = [d for d in dirs if d not in ("attic", "node_modules", ".git", "docs", "__pycache__")]
    for name in files:
        if name.endswith((".py", ".mjs", ".js", ".ts", ".tsx", ".yml", ".toml", ".sh")) and not name.startswith("test_"):
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                if names_it(f.read(), IDENT):
                    found.add(os.path.relpath(os.path.join(folder, name), ROOT).replace(os.sep, "/"))
assert names_it(f'x = "{IDENT}"', IDENT) and names_it("book_of(sheet, C.ARCHIVE_ID)", IDENT) and not names_it("ARCHIVED", IDENT)
new, gone = sorted(found - set(MAY)), sorted(set(MAY) - found)
assert not new, f"{new} can reach the saved sessions: read what it does to a saved tab, then add it to MAY in test_archive_writers.py"
assert not gone, f"{gone} no longer names the archive workbook: take it off MAY in test_archive_writers.py"
print(f"test_archive_writers: {len(found)} files can reach the saved sessions, all of them read")
