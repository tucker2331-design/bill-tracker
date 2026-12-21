"""One-off structure probe of Virginia's official historical election results site, run ONLY as a plain scheduled
GitHub Actions job (owner 2026-12-20: a non-AI job may download it). The site's robots.txt bars AI crawlers by name
and allows every other agent; this script checks that file first, with its own user-agent, and stops if it is not
allowed. At most 5 requests, 3 seconds apart.

Address scheme taken from public code that downloads this site (openelections-core `openelex/us/va`, and course
scripts in harris-ippp/hw-6-*): a search page lists elections as table rows `tr.election_item` with id
`election-id-<n>`; `/elections/download/<n>/precincts_include:0/` returns that election's results as CSV.

It prints STRUCTURE only — counts, column names, office ids and labels, one CSV header — so the real job can be written
against what the site serves, not a guess.
"""
import csv
import io
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

HOST = "https://historical.elections.virginia.gov"
UA = "bill-tracker-elections/0.1 (+https://github.com/tucker2331-design/bill-tracker)"
SEARCH = HOST + "/elections/search/year_from:2023/year_to:2023/stage:General"
DOWNLOAD = HOST + "/elections/download/{}/precincts_include:0/"
_last = [0.0]


def get(url):
    wait = 3 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:  # printed by the caller: a 404 is a structure fact, not a crash
        return e.code, e.headers.get("Content-Type", ""), b""


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.td_classes, self.options, self._sel, self._opt = [], set(), {}, None, None
        self.links, self.forms = set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.links.add(a["href"])
        elif tag == "script" and a.get("src"):
            self.links.add("script:" + a["src"])
        elif tag == "form":
            self.forms.append((a.get("action"), a.get("method")))
        elif tag == "tr" and "election_item" in (a.get("class") or ""):
            self.rows.append(a.get("id", ""))
        elif tag == "td" and self.rows:
            self.td_classes.add(a.get("class", ""))
        elif tag == "select":
            self._sel = a.get("name") or a.get("id")
        elif tag == "option" and self._sel:
            self._opt = a.get("value", "")

    def handle_endtag(self, tag):
        if tag == "select":
            self._sel = None

    def handle_data(self, data):
        if self._opt is not None and self._sel and data.strip():
            self.options.setdefault(self._sel, {})[self._opt] = data.strip()
            self._opt = None


def main():
    status, _, body = get(HOST + "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.decode("utf-8", "replace").splitlines())
    for u in (SEARCH, DOWNLOAD.format(1)):
        if not rp.can_fetch(UA, u):
            print(f"::error::robots.txt does not allow {UA} to fetch {u}; stopping")
            return 1
    print(f"robots.txt: HTTP {status}; allowed for this user-agent")
    status, ctype, body = get(HOST + "/")
    home = Page()
    home.feed(body.decode("utf-8", "replace"))
    print(f"home: HTTP {status} {ctype}; forms {home.forms}")
    text = body.decode("utf-8", "replace")
    print(f"home: {len(body)} bytes; links and scripts: {sorted(home.links)[:60]}")
    for word in ("api/", "fetch(", "graphql", "/search", "download", "electionstats", "__NEXT_DATA__", "ng-app"):
        k = text.find(word)
        if k >= 0:
            print(f"home mentions {word!r}: ...{text[max(0, k - 80):k + 120]!r}")
    for name, opts in home.options.items():
        hits = {k: v for k, v in opts.items() if any(w in v.lower() for w in ("delegate", "senate", "senator"))}
        print(f"home select {name!r}: {len(opts)} options; legislative: {hits}")
    p = None
    for url in (SEARCH, SEARCH.replace("/stage:General", "/office_id:1/stage:General")):
        status, ctype, body = get(url)
        p = Page()
        p.feed(body.decode("utf-8", "replace"))
        print(f"search {url}: HTTP {status} {ctype}; {len(p.rows)} election rows; first ids {p.rows[:5]}")
        print(f"row cell classes: {sorted(p.td_classes)}")
        if p.rows:
            break
    if not p.rows:
        print("::error::no election rows on either search page; the page shape differs from the public code")
        return 1
    eid = p.rows[0].rsplit("-", 1)[-1]
    status, ctype, body = get(DOWNLOAD.format(eid))
    rows = list(csv.reader(io.StringIO(body.decode("utf-8-sig", "replace"))))
    print(f"download {eid}: HTTP {status} {ctype}; {len(rows)} rows")
    for r in rows[:3]:
        print("  ", r[:12])
    return 0


if __name__ == "__main__":
    sys.exit(main())
