#!/usr/bin/env python3
"""One committee meeting as a readable, searchable transcript. A private demo (R&D), used by no job and no site.

Two sources, joined by the second:
  * the House's own video page (video.house.virginia.gov/videos/<id>): when each bill starts, the vote on it, and a
    marker when a member is up. Structured tags, never read out of the words;
  * the caption file of the same meeting in the Internet Archive collection "virginiageneralassembly" (text only).
What can break, and what shows it: the page changes shape -> no tags -> stops; captions are another meeting's or
shifted -> a bill's number is not heard near its mark -> printed in the check; a member marker is typed by hand, seconds
late -> shown as a marker at its time, never as the speaker of a line.

Run: python3 tools/transcripts/meeting_demo.py <page.html> <captions.vtt> <BILLS.CSV> <meeting.json> <out.html>
meeting.json: {"id","date","committee","length_min"}
"""
from __future__ import annotations

import csv
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LEAD = 30          # seconds shown before a bill's mark: the marks run late (measured up to 24 s, 2026-02-05 meeting)
CUE = re.compile(r"(\d+):(\d\d):(\d\d)[.,](\d+) --> (\d+):(\d\d):(\d\d)[.,](\d+)[^\n]*\n((?:(?!\d+:\d\d:\d\d[.,]\d+ -->)[^\n]*\n?)*)")
BILL = re.compile(r"^[HS][BJR] \d+$")


def caption_lines(text: str) -> list:
    """[(second, words)] from .vtt or .srt (whose cue numbers are dropped). YouTube's captions roll (each line comes three times, between 10 ms cues): repeats dropped."""
    raw = []
    for m in CUE.finditer(text):
        t = [int(x) for x in m.groups()[:8]]
        a, b = t[0] * 3600 + t[1] * 60 + t[2] + t[3] / 1000, t[4] * 3600 + t[5] * 60 + t[6] + t[7] / 1000
        raw.append((a, b, re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>|\n\s*\d+\s*$", "", m[9]))).strip()))
    if sum(1 for a, b, _ in raw if b - a <= 0.015) <= len(raw) * 0.2:
        return [(a, t) for a, _b, t in raw if t]
    out, last = [], ""
    for a, b, t in raw:
        if b - a > 0.015:
            new = t[len(last):].strip() if last and t.startswith(last) else t
            if new:
                out.append((a, new))
        last = t
    return out


def turns(lines: list) -> list:
    """[[second, words]], a new one at each speaker-change mark (">>")."""
    out: list = []
    for a, t in lines:
        head, *rest = t.split(">>")
        if out:
            out[-1][1] += " " + head
        elif head.strip():
            out.append([a, head])
        out.extend([a, p] for p in rest)
    return [[a, re.sub(r"\s+", " ", t).strip()] for a, t in out if t.strip()]


def marks(page: str) -> list:
    """[(second, name, vote)] from the House page's tags."""
    plain = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()  # noqa: E731
    page = re.sub(r'data-action="[^"]*"', "", page)
    out = []
    for part in re.split(r'(?=<[a-z]+[^>]*id="vote-preview-chapter-)', page)[1:]:
        m = re.search(r'data-seconds="(\d+)"[^>]*>(.*?)</a>', part, re.S)
        v = re.search(r'<div class="text-\[13px\][^>]*>(.*?)</div>', part, re.S)
        if m:
            out.append((int(m[1]), plain(m[2]), plain(v[1]) if v else ""))
    return sorted(out)


def build(page: str, vtt: str, bills_csv: str, meeting: dict) -> dict:
    tags = marks(page)
    said = caption_lines(vtt)
    if not any(BILL.match(n) for _, n, _ in tags) or not said:
        raise SystemExit("no bill marks or no captions: nothing is guessed")
    with open(bills_csv, encoding="utf-8-sig", errors="replace") as fh:
        titles = {r["Bill_id"].strip(): r for r in csv.DictReader(fh)}
    starts = [(s, n, v) for s, n, v in tags if BILL.match(n)]
    items = []
    for i, (s, n, v) in enumerate(starts):
        a, z = s - LEAD, (starts[i + 1][0] - LEAD if i + 1 < len(starts) else 10 ** 9)
        # cut by bill first, join a speaker's lines second: a speech can run on into the next bill
        rows = [{"t": int(t), "say": w} for t, w in turns([x for x in said if a <= x[0] < z])]
        rows += [{"t": t, "mark": m} for t, m, _ in tags if a <= t < z and not BILL.match(m)]
        row = titles.get(n.replace(" ", ""), {})
        num = n.split()[1]
        near = " ".join(w for t, w in said if a <= t < s + 300)
        items.append({"bill": n, "s": s, "vote": v, "title": row.get("Bill_description", ""),
                      "patron": row.get("Patron_name", ""), "heard": bool(re.search(rf"\b{num}\b", near)),
                      "rows": sorted(rows, key=lambda r: (r["t"], "say" in r))})
    return {**meeting, "bills": items, "words": sum(len(w.replace(">>", " ").split()) for _, w in said)}


def main(argv: list) -> None:
    page, vtt, bills_csv, meeting, out = argv
    read = lambda p: open(p, encoding="utf-8")  # noqa: E731
    with read(page) as a, read(vtt) as b, read(meeting) as c:
        data = build(a.read(), b.read(), bills_csv, json.load(c))
    missed = [b["bill"] for b in data["bills"] if not b["heard"]]
    print(f"{len(data['bills'])} bills, {data['words']:,} words; bill number heard within 5 min of its mark: "
          f"{len(data['bills']) - len(missed)} of {len(data['bills'])}; not heard: {missed or 'none'}")
    with read(os.path.join(HERE, "meeting_demo.html")) as t, \
            read(os.path.join(HERE, "..", "design_mocks", "desktop", "chrome.css")) as css:
        body = t.read().replace("/*CHROME*/", css.read()).replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(body)


if __name__ == "__main__":
    main(sys.argv[1:])
