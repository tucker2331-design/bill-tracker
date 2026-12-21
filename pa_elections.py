"""Pennsylvania's Election_Results and District_Vote tabs: every State House and State Senate race since the current
district map (2022), and the 2024 presidential vote inside each House district, for the legislator page's
Elections section. Rebuilt daily by "PA · Elections · Update".

SOURCES
  * OpenElections `openelections/openelections-data-pa` on GitHub (docs/knowledge/election_results_sources.md):
    one request for the repository tree (api.github.com), then each chosen CSV from raw.githubusercontent.com AT THE
    TREE'S COMMIT, cached by the file's git hash — a file is downloaded again only when its content changed.
  * PA's member feeds (palegis.us bulk RSS, through states/pa_fetch.PoliteFetcher — the rules every PA job follows):
    which counties make up each district (elections/pa.py, completeness only).

FAILS LOUD, NEVER PARTIAL. A tree marked truncated, a file without the expected columns, a Senate race for a seat the
parity rule says was not up, a county name the results never use, or the same party twice in a general after the
fold: the run raises and the previous tabs stay. Holes the source has (Philadelphia 2024 districts labelled NA, a
county missing a race) are published as counts and as rows marked incomplete — never as "no race".

Usage:  python3 pa_elections.py             # build and write (needs PA_SPREADSHEET_ID and GCP_CREDENTIALS)
        python3 pa_elections.py --dry-run   # build, print the counts, write nothing
"""
import collections
import datetime
import hashlib
import json
import os
import sys
import urllib.request

from elections import openelections as OE
from elections import pa as EP
from states import pa_fetch
from states.pa import PA

SHEET = os.environ.get("PA_SPREADSHEET_ID") or "1ubknsyuzd0Oxl1t9t5FebcNa26zZzCqBnW-N_-sfaAg"
TAB, DISTRICT_TAB = "Election_Results", "District_Vote"
TREE_URL = f"https://api.github.com/repos/{EP.REPO}/git/trees/{{ref}}?recursive=1"
RAW_URL = f"https://raw.githubusercontent.com/{EP.REPO}/{{commit}}/{{path}}"
BRANCH_URL = f"https://api.github.com/repos/{EP.REPO}/branches/master"
PRESIDENT_YEAR = "2024-11-05"     # the presidential general shown as "how the district votes"; checked to exist


def _get(url: str, timeout: int = 120) -> bytes:
    headers = {"User-Agent": pa_fetch.USER_AGENT, "Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"   # Actions' own token: a higher rate limit, nothing else
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
        return resp.read()


def fetch_file(commit: str, entry: dict, cache_dir: str, stats: collections.Counter) -> str:
    """A results file's text, from the cache when its git hash is unchanged. The bytes are checked against that hash
    (git's blob hash), so a cut-off download can never be cached or read."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, entry["sha"] + ".csv")
    if os.path.exists(path):
        stats["files_from_cache"] += 1
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "replace")
    body = _get(RAW_URL.format(commit=commit, path=entry["path"]), timeout=300)
    blob = hashlib.sha1(b"blob %d\0" % len(body) + body).hexdigest()
    if blob != entry["sha"]:
        raise RuntimeError(f"DATA_ANOMALY: {entry['path']} downloaded {len(body)} bytes that do not match its git hash")
    with open(path + ".part", "wb") as fh:
        fh.write(body)
    os.replace(path + ".part", path)
    stats["files_downloaded"] += 1
    return body.decode("utf-8", "replace")


def build(tree: list, commit: str, member_feeds: dict, cache_dir: str):
    """(results grid, district grid, stats). Pure apart from the file reads."""
    stats: collections.Counter = collections.Counter()
    counties = EP.seat_counties(member_feeds)
    feed_seats = collections.Counter(ch for ch, _ in counties)
    if dict(feed_seats) != EP.SEATS:
        raise RuntimeError(f"DATA_ANOMALY: the member feeds list {dict(feed_seats)} seats, expected {EP.SEATS}")
    picks = EP.pick_files(tree)
    unrecognised = picks.pop("unrecognised")
    rows, presidential, seen_all = [], {}, {}
    result_counties: set = set()
    # Districts for rows that carry none, from another regular election of the same map (OE module doc, DISTRICT
    # FILL). Donor maps per regular election; each election tries the others nearest in date first.
    maps = {}
    for key, files in picks.items():
        if not files[0]["info"]["special"]:
            m: dict = {}
            for f in files:
                m.update(OE.precinct_districts(fetch_file(commit, f, cache_dir, collections.Counter())))
            maps[key] = (files[0]["info"]["date"], m)
    def donors(key):
        day = int(picks[key][0]["info"]["date"].replace("-", ""))
        return [maps[k] for k in sorted((k for k in maps if k != key),
                                        key=lambda k: (abs(int(maps[k][0].replace("-", "")) - day), k))]
    for key, files in sorted(picks.items()):
        info = dict(files[0]["info"])
        races: dict = collections.defaultdict(collections.Counter)
        seen: dict = {}
        present: dict = {}
        pres_text = []
        fill: dict = {}
        for f in files:
            text = fetch_file(commit, f, cache_dir, stats)
            if not info["special"]:
                fill = OE.fill_districts(text, donors(key), stats, info["date"])
            for race, cands in OE.read(text, stats, seen, present, fill).items():
                races[race].update(cands)
            if info["date"] == PRESIDENT_YEAR and info["stage"] == "general" and not info["special"]:
                pres_text.append((text, fill))
        if info["special"] and info["special_seat"]:
            # A special's file is about one seat; any other race in it is ignored and counted.
            want = info["special_seat"]
            stats["special_other_races"] += sum(1 for r in races if r != want)
            races = {r: c for r, c in races.items() if r == want}
        rows += OE.race_rows(races, info, files[0]["path"] if len(files) == 1 else
                             f"{len(files)} county files of {info['date']}", one_nominee_per_party=True, counts=stats,
                             seen=seen, present=present)
        for (ch, d), cs in seen.items():
            seen_all[(info["date"], ch, d)] = seen_all.get((info["date"], ch, d), set()) | cs
            result_counties |= cs
        if len(pres_text) == 1:                        # the statewide precinct file (county files are not joined)
            presidential = OE.district_president(pres_text[0][0], EP.OFFICE["House"], stats, pres_text[0][1])
    unknown = sorted({c for cs in counties.values() for c in cs} - result_counties)
    if unknown:
        raise RuntimeError(f"DATA_ANOMALY: member-feed county name(s) never seen in the results: {unknown}")
    EP.mark_complete(rows, seen_all, counties, stats)
    repeats = OE.repeated_totals(rows)
    for r in rows:
        if (r["date"], r["chamber"], r["district"], r["stage"]) in repeats:
            r["reconciled"] = False
    stats_repeats = [" ".join(k) for k in repeats]
    twice = OE.same_party_twice(rows)
    if twice:
        raise RuntimeError(f"DATA_ANOMALY: a general lists two candidates of one party after the fold: {twice[:10]}")
    coverage = {}
    for date in sorted({r["date"] for r in rows if r["stage"] == "general" and not r["special"]}):
        if not EP.legislative_general(int(date[:4])):
            stats_odd = [r for r in rows if r["date"] == date and not r["special"]]
            if stats_odd:                              # an odd-year general with legislative races: rule broken
                raise RuntimeError(f"DATA_ANOMALY: {date} (odd year) has {len(stats_odd)} regular legislative rows")
            continue
        cov = OE.coverage([r for r in rows if not r["special"]], EP.seats_up(int(date[:4])), date)
        if any(c["outside_seats_up"] for c in cov.values()):
            raise RuntimeError(f"DATA_ANOMALY: {date} has races for seats the parity rule says were not up: {cov}")
        coverage[date] = {ch: {k: c[k] for k in ("seats_up", "seats_with_race", "missing")} for ch, c in cov.items()}
    if not presidential:
        raise RuntimeError(f"DATA_ANOMALY: no presidential results joined to House districts for {PRESIDENT_YEAR}")
    dgrid = [EP.DISTRICT_HEADER]
    pres_seen = {d for (date, ch, d) in seen_all if date == PRESIDENT_YEAR and ch == "House"}
    for d in sorted(presidential, key=int):
        v = presidential[d]
        missing = sorted(counties.get(("House", d), set()) - seen_all.get((PRESIDENT_YEAR, "House", d), set()))
        dgrid.append(["House", d, PRESIDENT_YEAR[:4], "President", v.get("D", 0), v.get("R", 0), v.get("other", 0),
                      "Y" if d in pres_seen and not missing else "N", ", ".join(missing), "OpenElections"])
    summary = OE.summarize(stats)
    summary.update({"files_unrecognised": unrecognised, "coverage": coverage, "commit": commit,
                    "races_repeated_total": stats_repeats,
                    "races": len({(r["date"], r["chamber"], r["district"], r["stage"], r["contest_party"]) for r in rows}),
                    "races_incomplete": len({(r["date"], r["chamber"], r["district"]) for r in rows if not r["complete"]}),
                    "district_vote_rows": len(dgrid) - 1})
    return EP.grid(rows), dgrid, summary


def main(argv):
    dry = "--dry-run" in argv
    branch = json.loads(_get(BRANCH_URL))
    commit = branch["commit"]["sha"]
    tree = json.loads(_get(TREE_URL.format(ref=commit)))
    if tree.get("truncated"):
        raise RuntimeError("DATA_ANOMALY: GitHub truncated the OpenElections tree; files would be missed")
    fetcher = pa_fetch.PoliteFetcher(os.environ.get("PA_CACHE_DIR", ".pa_cache"))
    feeds = {ch: fetcher.get(PA.urls["members"].format(chamber=ch)) for ch in EP.CHAMBERS}
    grid, dgrid, stats = build(tree["tree"], commit, feeds, os.environ.get("ELECTIONS_CACHE_DIR", ".elections_cache"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stats.update({"data_as_of": now, "requests_made_palegis": fetcher.requests_made})
    print(json.dumps(stats, ensure_ascii=False, default=list))
    if dry:
        return 0
    creds = os.environ.get("GCP_CREDENTIALS")
    if not creds or not os.environ.get("PA_SPREADSHEET_ID"):
        print("::error::PA_SPREADSHEET_ID and GCP_CREDENTIALS must both be set to write; nothing was written")
        return 1
    import sheets_retry
    import sheet_replace
    from google.oauth2.service_account import Credentials
    gc = sheets_retry.authorize(Credentials.from_service_account_info(
        json.loads(creds), scopes=["https://www.googleapis.com/auth/spreadsheets"]))
    sheet = gc.open_by_key(SHEET)
    stamp = json.dumps(stats, ensure_ascii=False, default=list)
    sheet_replace.replace_or_create(sheet, TAB, [r + ([stamp] if i == 0 else []) for i, r in enumerate(grid)])
    sheet_replace.replace_or_create(sheet, DISTRICT_TAB, dgrid)
    print(f"{TAB}: ok ({len(grid) - 1} rows); {DISTRICT_TAB}: ok ({len(dgrid) - 1} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
