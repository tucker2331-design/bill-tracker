#!/usr/bin/env python3
"""Every cell the Bill_Tracker writer touches in its one batched write must be DISTINCT.

Regression for the 2026-07-30 -> 2026-09-28 collision: completeness moved T -> U onto cadence's
BILL_LAST_RUN_CELL (U1), so the batch wrote the trust payload to U1 and then overwrote it with a timestamp --
every cycle, silently. Runs the REAL write_bill_tracker against a fake gspread, captures the batch ranges,
and checks (1) no two ranges share a top-left cell, (2) the completeness payload survives as the value at
its cell, (3) the prior-payload read happens at the same cell the payload is written to, (4) no data column
reaches a metadata cell (the co-patron column would have landed on U1 again), (5) the co-patron column is
written as JSON at the header's position.

Run: python3 test_bill_tracker_cells.py
"""
import json, os, re, sys
from unittest import mock

import bill_tracker as bt
import cadence

FAILS = 0


def check(name, ok, detail=""):
    global FAILS
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    FAILS += 0 if ok else 1


class FakeWS:
    def __init__(self):
        self.row_count, self.col_count, self.batches, self.read = 10, 10, [], []
    def resize(self, rows, cols):
        self.row_count, self.col_count = rows, cols
    def acell(self, a1):
        self.read.append(a1)
        return mock.Mock(value=None)
    def clear(self):
        pass
    def col_values(self, n):
        return ["Bill"]
    def batch_update(self, updates, **kw):      # value_input_option=... is a real gspread keyword (Tick_Gate uses it)
        self.batches.append(updates)


def main():
    comp_cell = getattr(bt, "COMPLETENESS_CELL", None)
    check("completeness cell is a named constant that differs from the cadence marker",
          comp_cell is not None and comp_cell != cadence.BILL_LAST_RUN_CELL,
          f"{comp_cell} vs {cadence.BILL_LAST_RUN_CELL}")
    ws, gate = FakeWS(), FakeWS()
    sheet = mock.Mock()
    # Tick_Gate is its own tab (going private A1): give it its own fake, so the bill tab's batch stays the last one
    sheet.worksheet.side_effect = lambda name: gate if name == cadence.TICK_GATE_TAB else ws
    rec = {"bill": "HB1", "title": "t", "status_lis": "s", "outcome": "in_progress", "outcome_origin": "keyword_fallback",
           "patron": "p", "patron_id": "H1", "chamber": "House", "crossed_over": False, "floor_house": "",
           "floor_senate": "", "last_committee": "", "referral_count": 0, "latest_vote": {}, "upcoming": [],
           "last_action_date": "", "history": [], "data_as_of_utc": "x", "source": "LIS", "legislation_class": "",
           "copatrons": [{"name": "A B", "member_id": "H0001", "role": "Co-Patron"}]}
    comp = {"universe_count": 1, "records_written": 1}
    with mock.patch.dict(os.environ, {"GCP_CREDENTIALS": "{}"}), \
         mock.patch.object(bt, "Credentials") as C, mock.patch.object(bt.gspread, "authorize") as A:
        A.return_value.open_by_key.return_value = sheet
        C.from_service_account_info.return_value = None
        out = bt.write_bill_tracker([rec], comp)
    check("a published run tells the caller so (it then writes the companion tabs)", out[3] is True, str(out[3]))
    gate_rows = [u["values"][0] for b in gate.batches for u in b if u["range"] != "A1:D1"]
    check("a successful write moves the bill's Tick_Gate row forward (Codex #279)",
          len(gate_rows) == 1 and gate_rows[0][0] == "bill_tracker.yml" and gate_rows[0][3] == "full cycle succeeded",
          f"gate rows {gate_rows}")
    # Replay the last batch CELL BY CELL, as Sheets does (the writer sends one padded block plus any cells beside it;
    # sheet_replace, audit #179). A cell written twice would be a collision: the last write would win silently.
    from gspread.utils import a1_to_rowcol, rowcol_to_a1
    cells, writes = {}, {}
    for u in ws.batches[-1]:
        r0, c0 = a1_to_rowcol(u["range"].split(":")[0])
        for i, row in enumerate(u["values"]):
            for j, v in enumerate(row):
                a1 = rowcol_to_a1(r0 + i, c0 + j)
                writes[a1] = writes.get(a1, 0) + 1
                cells[a1] = v
    twice = [a for a, n in writes.items() if n > 1]
    check("no cell is written twice in the batch", not twice, f"cells {twice[:5]}")
    survived = [a for a, v in cells.items()
                if isinstance(v, str) and v.startswith("{") and json.loads(v).get("universe_count") == 1]
    check("the completeness payload SURVIVES the batch, at the completeness cell", survived == [comp_cell],
          f"payload at {survived}")
    check("the prior-payload read is the cell the payload survives at", bool(survived) and survived[0] in ws.read,
          f"read {ws.read}, payload at {survived}")
    data_cols = len(bt.BILL_TRACKER_HEADER)
    meta_cols = {k: bt._col_number(c) for k, c in bt.METADATA_CELLS.items()}
    check("no data column reaches a metadata cell", all(n > data_cols for n in meta_cols.values()),
          f"{data_cols} data columns vs metadata {meta_cols}")
    nrows = 2   # header + the one record
    grid = [[cells.get(rowcol_to_a1(r, c), "") for c in range(1, data_cols + 1)] for r in range(1, nrows + 1)]
    stray = [a for a, v in cells.items() if v != "" and a1_to_rowcol(a)[1] > data_cols and a not in bt.METADATA_CELLS.values()]
    check("row 1 header and every data row fill the header's width, nothing beyond but the metadata cells",
          grid[0] == list(bt.BILL_TRACKER_HEADER) and not stray, f"header {grid[0][:3]}…, stray {stray[:5]}")
    blank_below = all(v == "" for a, v in cells.items() if a1_to_rowcol(a)[0] > nrows)
    check("every row below the table is written blank (stale rows cleared in the same request)", blank_below)
    ci = bt.BILL_TRACKER_HEADER.index("Co-Patrons (JSON)")
    check("co-patrons written as JSON at the header's column",
          len(grid) > 1 and json.loads(grid[1][ci]) == rec["copatrons"], f"row {grid[1:2]}")
    # Publish breaker: a prior payload in the SAME session with MORE bills -> no tab write, one payload stamp, no tick.
    class HeldWS(FakeWS):
        def __init__(self, prior):
            super().__init__(); self.prior, self.updates = prior, []
        def col_values(self, n):
            return ["Bill"] + [f"HB{i}" for i in range(9999)]
        def acell(self, a1):
            self.read.append(a1)
            return mock.Mock(value=self.prior if a1 == comp_cell else None)
        def update(self, values, range_name, value_input_option=None):
            self.updates.append((range_name, values))
    hws, hgate = HeldWS(json.dumps({"session_code": "20271", "records_written": 9999, "universe_count": 9999})), FakeWS()
    hsheet = mock.Mock()
    hsheet.worksheet.side_effect = lambda name: hgate if name == cadence.TICK_GATE_TAB else hws
    hcomp = {"universe_count": 1, "records_written": 1, "session_code": "20271"}
    with mock.patch.dict(os.environ, {"GCP_CREDENTIALS": "{}"}), \
         mock.patch.object(bt, "Credentials") as C2, mock.patch.object(bt.gspread, "authorize") as A2:
        A2.return_value.open_by_key.return_value = hsheet
        C2.from_service_account_info.return_value = None
        hout = bt.write_bill_tracker([rec], hcomp)
    check("a held run tells the caller so: no companion tab may publish from it (Codex #317)", hout[3] is False,
          str(hout[3]))
    stamped = json.loads(hws.updates[0][1][0][0]) if hws.updates else {}
    check("publish breaker: a shrink within the session writes NO rows, stamps the prior payload, and leaves the tick gate",
          not hws.batches and len(hws.updates) == 1 and hws.updates[0][0] == comp_cell
          and stamped.get("records_written") == 9999 and stamped.get("publish_held_runs") == 1 and not hgate.batches
          and hcomp["publish_held_runs"] == 1, f"batches {len(hws.batches)} updates {hws.updates[:1]} gate {hgate.batches}")
    check("_col_number reads multi-letter columns", bt._col_number("AA1") == 27 and bt._col_number("Z1") == 26)
    print(f"\n{'ALL PASS' if not FAILS else str(FAILS) + ' FAILED'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
