"""Local-only readiness census for the queued VA same-day signal, on corrected-venue rows.

A source vote-ID suffix is an ORDER PROXY, not proven within-day chronology. This
script never fits a model or issues calls; it measures join/exclusion opportunity.
Reads trusted project pickles and committed authorized-session CSVs, no network.
"""
import argparse
import collections
import csv
import datetime as dt
import io
import json
from pathlib import Path
import pickle
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/historical_cache'))
from fetch import read_cached


DATE_FORMS = ('%m/%d/%Y', '%Y-%m-%d', '%m/%d/%Y %H:%M:%S')


def _parse(raw, form):
    try:
        return dt.datetime.strptime(raw.strip(), form).date().isoformat()
    except ValueError:
        return None   # this form does not fit; the caller tries the next one and counts a row no form fits


def day(raw):
    """ISO day for a LIS date in any known form; None when none fits (the caller counts it as unreadable)."""
    return next((d for d in (_parse(raw, f) for f in DATE_FORMS) if d), None)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('calibration', type=Path); ap.add_argument('output', type=Path)
    args = ap.parse_args()
    rows = pickle.loads((args.calibration / '.cache/fv_rows_venuefix.pkl').read_bytes())
    calls = pickle.loads((args.calibration / '.cache/armC_venuefix.pkl').read_bytes())
    first = pickle.loads((args.calibration / 'first_vote_cache_venuefix.pkl').read_bytes())['rc']
    report = {'status': 'readiness_only_not_a_model', 'chronology_proven': False,
              'reason': 'V<n> suffix order has not been independently verified as within-day chronology. No gain or live availability claimed.',
              'years': {}}
    for year, arm in [(2025, 'confirm'), (2026, 'repeat')]:
        census = collections.Counter()
        history = collections.defaultdict(set)
        for h in csv.DictReader(io.StringIO(read_cached(f'{year}1', 'HISTORY.CSV'))):
            date = day(h['History_date'])
            if date:
                history[h['History_refid'].strip()].add((re.sub(r'\s+', '', h['Bill_id']), date))
            else:
                census['history_dates_unreadable'] += 1   # counted into the report, never silently dropped
        events = {}
        seen_ids, duplicate_ids = set(), set()
        for r in csv.reader(io.StringIO(read_cached(f'{year}1', 'VOTE.CSV'))):
            if not r:
                continue
            vid = r[0].strip(); census['source_vote_rows'] += 1
            if vid in seen_ids:
                duplicate_ids.add(vid)
            seen_ids.add(vid)
            match = re.fullmatch(r'([HS]\d+)V(\d+)', vid)
            if not match:
                census['no_room_sequence_shape'] += 1
                continue
            n = sum(r[i].strip().strip('"').upper() in ('Y', 'N') for i in range(2, len(r), 2))
            if not 1 <= n <= 22:
                census['not_unambiguous_small_room_by_ballot_count'] += 1
                continue
            refs = history.get(vid, set())
            if len(refs) != 1:
                census['missing_or_ambiguous_history_join'] += 1
                continue
            bill, date = next(iter(refs))
            events[vid] = dict(vid=vid, prefix=match[1], seq=int(match[2]), bill=bill, date=date, n=n)
        census['duplicate_source_vote_ids_excluded'] = len(duplicate_ids)
        for vid in duplicate_ids:
            events.pop(vid, None)
        rooms = collections.defaultdict(list)
        by_bill_day = collections.defaultdict(list)
        for e in events.values():
            rooms[(e['prefix'], e['date'])].append(e)
            by_bill_day[(e['bill'], e['date'])].append(e)
        for group in rooms.values():
            for i, e in enumerate(sorted(group, key=lambda e: e['seq'])):
                e['proxy_prior_events'] = i
        target = [r for r in rows if r['yr'] == year and r['y'] >= 0]
        if len(calls[arm]['keys']) != len(calls[arm]['p']):
            raise ValueError('cached prediction/key length mismatch')
        pred = {(tuple(k[0]), k[1]): float(p) for k,p in zip(calls[arm]['keys'], calls[arm]['p'])}
        if len(pred) != len(calls[arm]['keys']):
            raise ValueError('duplicate cached prediction key')
        for r in target:
            census['target_ballots'] += 1
            key = (tuple(r['bill']), r['who'])
            if key not in pred:
                raise ValueError(f'missing cached prediction {key}')
            hard = abs(pred[key] - .5) < .31
            census['target_abstentions'] += int(hard)
            if not (r['ven_com'] or r['ven_sub']):
                census['excluded_corrected_floor_targets'] += 1
                continue
            rc = first[tuple(r['bill'])][0]
            candidates = [e for e in by_bill_day[(re.sub(r'\s+', '', r['bill'][1]), rc[0])]
                          if e['n'] == len(rc[4])]
            if len(candidates) != 1:
                census['excluded_nonunique_first_event_join_ballots'] += 1
                continue
            census['joined_ballots'] += 1
            if candidates[0]['proxy_prior_events']:
                census['ballots_with_proxy_earlier_room_event'] += 1
                census['abstentions_with_proxy_earlier_room_event'] += int(hard)
        census['source_joinable_small_room_events'] = len(events)
        report['years'][str(year)] = dict(census)
        print(year, dict(census), flush=True)
    report['next_required'] = ['Prove event order from source timestamps/ordered record; ID shape alone is insufficient.',
        'Require a unique bill/date/venue/roster join; do not pick minimum ID among competing votes.',
        'Fit only earlier-session labels, evaluate next session and preserve whole-bill grouping.',
        'Keep .31 policy unchanged; any richer arm needs independent next-session evidence before serving.']
    args.output.write_text(json.dumps(report,indent=2)+'\n')


if __name__ == '__main__':
    main()
