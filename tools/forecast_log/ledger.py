"""An add-only record of forecasts: what was said, when, and proof that it was not changed later.

Each run adds one entry: the forecasts, the time, and a SHA-256 seal over both and over the entry before it. So changing, removing or reordering any old
entry breaks every seal after it. The seals (no forecasts) also go to the public repo (seals.py), where GitHub stamps the time; the forecasts stay in the
private sheet. To change an old forecast unseen, someone would have to rewrite both.

ASSUMED, how it breaks, what notices: a seal reaches GitHub within the same run. If it doesn't, the run fails and the next one sends every seal that
is missing, with GitHub's later time: a forecast counts only from the time its seal was public.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json

HEADER = ["Entry", "MadeAtUTC", "Stream", "Before", "Seal", "Forecasts", "Data (gzip, base64)"]     # data runs on into the columns to the right
CELL = 45_000                       # a Google Sheets cell holds 50,000 characters
START = "0" * 64


def seal(n: int, at: str, stream: str, before: str, data: str) -> str:
    return hashlib.sha256("\n".join((str(n), at, stream, before, data)).encode()).hexdigest()


def pack(rows: list) -> str:
    text = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return base64.b64encode(gzip.compress(text.encode(), mtime=0)).decode()


def unpack(data: str) -> list:
    return json.loads(gzip.decompress(base64.b64decode(data)))


def entry(old: list, at: str, stream: str, rows: list) -> list:
    """The sheet row to add after `old` (the rows already there, header left out)."""
    n, before = (int(old[-1][0]) + 1, old[-1][4]) if old else (1, START)
    if old and at < old[-1][1]:
        raise RuntimeError(f"DATA_ANOMALY: the clock says {at}, before the last entry's {old[-1][1]}; nothing added")
    data = pack(rows)
    return [str(n), at, stream, before, seal(n, at, stream, before, data), str(len(rows))] + [data[i:i + CELL] for i in range(0, len(data), CELL)]


def check(rows: list, public: dict | None = None) -> list:
    """What is wrong with the record; empty when nothing is. `public`: {entry number: (seal, time)} from seals.read()."""
    bad, before = [], START
    for i, r in enumerate(rows, 1):
        r = [str(x) for x in r]
        if r[0] != str(i):
            bad.append(f"entry {i} is missing or out of order (found {r[0]!r})")
            break
        if r[3] != before or seal(i, r[1], r[2], r[3], "".join(r[6:])) != r[4]:
            bad.append(f"entry {i} was changed after it was sealed")
            break
        if public is not None and i in public and public[i][0] != r[4]:
            bad.append(f"entry {i} does not match its public seal")
            break
        before = r[4]
    if public and max(public) > len(rows):
        bad.append(f"the public list has {max(public)} entries, the sheet only {len(rows)}")
    return bad


def read(rows: list, public: dict | None = None) -> list:
    """[(time it counts from, stream, forecasts)], oldest first. With `public`, only entries whose seal is public, from GitHub's time."""
    out = []
    for r in rows:
        if public is None:
            out.append((r[1], r[2], unpack("".join(r[6:]))))
        elif int(r[0]) in public:
            out.append((max(r[1], public[int(r[0])][1]), r[2], unpack("".join(r[6:]))))
    return out


def line(row: list) -> str:
    """One entry as the public repo shows it: no forecasts, only that they exist."""
    return json.dumps({"entry": int(row[0]), "made": row[1], "stream": row[2], "forecasts": int(row[5]), "seal": row[4]}, ensure_ascii=False)
