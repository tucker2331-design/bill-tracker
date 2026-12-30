"""A workbook in memory that behaves as Google's does for the calls we make, and the restore drill that runs on it (saved_tabs.py drill)."""
from __future__ import annotations

import copy
from typing import Any, Dict, List

import gspread

import saved_tabs as S

C = S.C


class Tab:
    def __init__(self, book: "Book", title: str, grid: List[List[Any]], rows: int = 0, cols: int = 0):
        self.spreadsheet, self.title, self.grid = book, title, copy.deepcopy(grid)
        self.row_count, self.col_count = rows or len(grid) + 1, cols or max([1] + [len(r) for r in grid])

    def get_values(self, value_render_option=None):
        return copy.deepcopy(self.grid)

    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols

    def batch_update(self, data, value_input_option):
        if value_input_option != "RAW" or len(data) != 1 or not data[0]["range"].startswith("A1:"):
            raise AssertionError("only a whole-tab replace is copied here")
        self.grid = copy.deepcopy(data[0]["values"])


class Book:
    def __init__(self, tabs: Dict[str, List[List[Any]]]):
        self.tabs = [Tab(self, t, g) for t, g in tabs.items()]

    def worksheets(self):
        return list(self.tabs)

    def worksheet(self, title):
        for t in self.tabs:
            if t.title == title:
                return t
        raise gspread.exceptions.WorksheetNotFound(title)

    def add_worksheet(self, title, rows, cols):
        self.tabs.append(Tab(self, title, [], rows, cols))
        return self.tabs[-1]

    def batch_update(self, body):
        p = body["requests"][0]["addSheet"]["properties"]
        self.add_worksheet(p["title"], p["gridProperties"]["rowCount"], p["gridProperties"]["columnCount"])

    def drop(self, title):
        self.tabs = [t for t in self.tabs if t.title != title]


def drill(archive, state_sheet, versions, today: str) -> int:
    """Every saved tab in turn is lost from a copy of the archive in memory. The watch must ring; the tab must come back, cell for cell, from
    what else we hold; the watch must then be quiet. Returns 1 if a step didn't work or a tab can't be brought back; each is named."""
    grids = {w.title: C.read(w) for w in archive.worksheets()}
    known = {t: (S.exactly(g), len(g), today) for t, g in grids.items()}
    states = {s for s, _ in S.bill_copies(grids)} | {m["state"] for t in grids for m in [S.COPY.match(t)] if m}
    # Only the bill list the pages read: a state's live tabs hold the finished session today and the next one tomorrow, so they prove nothing.
    books = {s: Book({w.title: C.read(w) for w in state_sheet(s).worksheets() if C._is_pages_copy(s, w.title)}) for s in sorted(states)}
    olds: list = []

    def older():                       # each of Google's versions is fetched once, and only as far back as a tab needs
        yield from olds
        for v in feed:
            olds.append(v)
            yield v
    feed = iter(versions())
    ops, failed, lost = Book({}), 0, []
    S.write_list(ops, known)
    quiet = S.look(Book(grids), ops, books.get, today, lambda _s: None)
    print(f"{len(grids)} saved tabs copied into memory; the watch says: {'; '.join(quiet[0]) or 'all well'}")
    failed += bool(quiet[0])
    for name, grid in sorted(grids.items()):
        book, line = Book(grids), f"{name} ({len(grid):,} rows): "
        book.drop(name)
        if not any(f"'{name}' is gone" in w for w in S.look(book, ops, books.get, today, lambda _s: None)[0]):
            print(f"::error::{line}lost, and the watch said nothing")
            failed += 1
            continue
        where, got, how = S.find(name, known[name][0], book, books.get, older)
        if got is None:
            lost.append(name)
            print(f"{line}NOT brought back: no other copy we hold matches")
            for label, tabs in olds:
                for title in (t for t in tabs if name.startswith(t[:25])):
                    print(f"    {label}, '{title}': {S.first_part(grid, S.from_excel(tabs[title]))}")
            continue
        C._put(book, {w.title: w for w in book.worksheets()}, name, got)
        part = C.difference(grid, C.read(book.worksheet(name)))
        print(f"{line}lost, noticed, and back from {where}" + (f"; differs only in the job's summary ({part})" if how == "data" else ""))
        failed += how == "whole" and bool(part)
    for (state, session), prints in sorted(S.bill_copies(grids).items()):
        name = f"{C.SITE_TAB} {session}"
        page, was = books[state].worksheet(name), C.read(books[state].worksheet(name))
        page.grid = page.grid[: len(page.grid) // 2]
        rang = S.judge_page(state, session, C.read(page), prints)
        print(f"{state}: half of '{name}' lost. " + S.mend_page(books[state], Book(grids), state, session))
        failed += not rang or bool(S.judge_page(state, session, C.read(page), prints)) or C._bills(was) != C._bills(C.read(page))
    print(f"{len(grids) - len(lost)} of {len(grids)} saved tabs can be brought back today; {len(olds)} of Google's older versions were opened")
    for name in lost:
        print(f"::error::only one copy is held: {name}")
    if failed:
        print(f"::error::{failed} step(s) of the drill did not work")
    return 1 if failed or lost else 0
