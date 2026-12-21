"""Local-only PA ablation: strict earlier-day priors, no motion/venue/cosponsor features.

Research only: names are exact normalized research keys, not production identities;
actual event membership is a retrospective target population, not a prospective roster.
No original/frozen research file is changed. No network, writes only the report argument.
"""
import argparse
import collections
import csv
import datetime as dt
import io
import hashlib
import random
import json
from pathlib import Path
import re
import sys
import zipfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from legislators.pa_history import rollcall_kind


def rows(z, suffix, optional=False):
    names = [n for n in z.namelist() if n.endswith('_' + suffix + '.csv')]
    if not names and optional:
        return
    if len(names) != 1:
        raise ValueError(f'{suffix}: expected one table, got {names}')
    with z.open(names[0]) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))


def norm(s):
    return re.sub(r'[^A-Z]', '', s.upper())


def legislative_date(raw):
    # PA's legislative day, not the reader's timezone or UTC day. Date-only source values remain dates.
    stamp = dt.datetime.fromisoformat(raw.replace('Z', '+00:00'))
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(ZoneInfo('America/New_York'))
    return stamp.date().isoformat()


def load(directory, identity="exact-name"):
    events, census = [], {}
    for path in sorted(directory.glob('PA_*.zip')):
        match = re.match(r'PA_(20\d\d)-(20\d\d)_csv_', path.name)
        if not match:
            continue  # specials must never be merged into their regular session
        session = int(match[1])
        with zipfile.ZipFile(path) as z:
            org = {r['id']: r['classification'] for r in rows(z, 'organizations', optional=True)}
            bills = {r['id']: r['identifier'] for r in rows(z, 'bills')}
            sponsors = collections.defaultdict(set)
            for r in rows(z, 'bill_sponsorships'):
                if r['primary'].lower() == 'true':
                    sponsor = r['person_id'] if identity == 'source-id' else norm(r['name'])
                    if sponsor:
                        sponsors[r['bill_id']].add(sponsor)
            urls = collections.defaultdict(list)
            for r in rows(z, 'vote_sources'):
                urls[r['vote_event_id']].append(r['url'])
            stats = collections.Counter()
            meta = {}
            for r in rows(z, 'votes'):
                stats['events'] += 1
                chamber = org.get(r['organization_id'])
                bill = bills.get(r['bill_id'], '')
                if chamber not in ('lower', 'upper') or not re.fullmatch(r'[HS]B\s*\d+', bill):
                    stats['excluded_no_chamber_or_not_bill'] += 1
                    continue
                try:
                    date = legislative_date(r['start_date'])
                except ValueError:
                    stats['excluded_undated'] += 1
                    continue
                sp = sponsors.get(r['bill_id'], set())
                meta[r['id']] = dict(eid=r['id'], session=session, chamber=chamber,
                    bill=bill, date=date, sponsor=next(iter(sp)) if len(sp) == 1 else '',
                    venue=rollcall_kind(urls[r['id']])[0], ballots={}, missing_identity_binary=0)
            conflicts = set()
            for r in rows(z, 'vote_people'):
                e = meta.get(r['vote_event_id'])
                if not e:
                    continue
                stats['target_ballot_rows'] += 1
                name = r['voter_id'] if identity == 'source-id' else norm(r['voter_name'])
                if r['option'] not in ('yes', 'no'):
                    stats['excluded_nonbinary'] += 1
                    continue
                if not name:
                    stats['excluded_missing_identity_binary'] += 1
                    e['missing_identity_binary'] += 1
                    continue
                key = (e['eid'], name)
                y = int(r['option'] == 'yes')
                if name in e['ballots']:
                    stats['duplicate_event_name_rows'] += 1
                    if e['ballots'][name] != y:
                        conflicts.add(key)
                else:
                    e['ballots'][name] = y
            for eid, name in conflicts:
                meta[eid]['ballots'].pop(name, None)
            stats['conflicting_event_name_keys'] = len(conflicts)
            first = collections.defaultdict(list)
            for e in meta.values():
                first[(e['bill'], e['chamber'])].append(e)
            for group in first.values():
                earliest = min(e['date'] for e in group)
                tied = [e for e in group if e['date'] == earliest]
                stats['first_bill_chamber_units'] += 1
                if len(tied) != 1:
                    stats['excluded_ambiguous_first_units'] += 1
                else:
                    tied[0]['target'] = True
                    stats['first_target_missing_identity_binary'] += tied[0]['missing_identity_binary']
                    stats['first_target_known_identity_binary'] += len(tied[0]['ballots'])
            events.extend(meta.values())
            census[str(session)] = dict(stats)
            print(session, dict(stats), flush=True)
    return events, census


def replay(events):
    # Every date's predictions are made before ANY of that day's labels enter history.
    counts = {k: collections.defaultdict(lambda: [0, 0]) for k in ('global', 'chamber', 'member', 'sponsor', 'pair')}
    targets = []
    by_day = collections.defaultdict(list)
    for e in events:
        by_day[e['date']].append(e)
    for date, group in sorted(by_day.items()):
        updates = []
        for e in group:
            ch, sp = e['chamber'], e['sponsor']
            for who, y in e['ballots'].items():
                keys = dict(global_='all', chamber=ch, member=(ch, who), sponsor=(ch, sp), pair=(ch, who, sp))
                keys['global'] = keys.pop('global_')
                gs, gn = counts['global']['all']
                base = (gs + 1) / (gn + 2)  # fixed Beta(1,1), strictly earlier-day observations
                rates = {}
                for kind, key in keys.items():
                    sy, n = counts[kind][key]
                    rates[kind] = (sy + 10 * base) / (n + 10)
                if e.get('target'):
                    targets.append(dict(session=e['session'], bill=e['bill'], chamber=ch,
                        venue=e['venue'], y=y, history=counts['member'][(ch, who)][1], rates=rates))
                updates.append((keys, y))
        for keys, y in updates:
            for kind, key in keys.items():
                counts[kind][key][0] += y
                counts[kind][key][1] += 1
    return targets


def metrics(rows, variant, edge):
    n, wrong, yes, bills = 0, 0, 0, set()
    total = len(rows)
    for r in rows:
        p = sum(r['rates'][k] * w for k, w in variant.items())
        yes += r['y']
        if abs(p - .5) >= edge:
            n += 1
            wrong += int((p >= .5) != bool(r['y']))
            bills.add((r['session'], r['bill']))
    return dict(population=total, called=n, wrong=wrong, called_bills=len(bills),
                accuracy=(1-wrong/n) if n else None, coverage=n/total if total else None,
                always_yes_accuracy=yes/total if total else None)



def cluster_interval(rows, variant, edge):
    groups = collections.defaultdict(lambda: [0, 0])
    for r in rows:
        p = sum(r['rates'][k] * w for k, w in variant.items())
        if abs(p - .5) >= edge:
            g = groups[(r['session'], r['bill'])]
            g[0] += 1
            g[1] += int((p >= .5) != bool(r['y']))
    values = list(groups.values())
    if not values:
        return None
    rng = random.Random(20261220)
    rates = []
    for _ in range(1000):
        sample = rng.choices(values, k=len(values))
        rates.append(1 - sum(g[1] for g in sample) / sum(g[0] for g in sample))
    rates.sort()
    return [rates[24], rates[974]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('directory', type=Path); ap.add_argument('output', type=Path)
    ap.add_argument('--identity', choices=['exact-name', 'source-id'], default='exact-name')
    args = ap.parse_args()
    events, census = load(args.directory, args.identity)
    targets = replay(events)
    variants = {'member': {'member': 1}, 'sponsor': {'sponsor': 1},
                'member_sponsor': {'member': .5, 'sponsor': .5},
                'pair_mix': {'member': .25, 'sponsor': .25, 'pair': .5}}
    validation = [r for r in targets if r['session'] == 2023]
    test = [r for r in targets if r['session'] == 2025]
    if not validation or not test:
        raise ValueError('need both regular 2023 and 2025 populations')
    report = dict(status='exploratory_not_servable', script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), census=census, selection_session=2023,
        test_session=2025, identity=args.identity, features='Earlier-day member/sponsor priors only; fixed smoothing. Identity mode reported separately. No party, final cosponsors, actual motion or venue inputs.',
        limitations=['Exact normalized names are research proxies, not validated production identities.',
                    'Target membership known retrospectively; requires a separate live roster/venue contract.',
                    'Contemporaneous primary sponsorship export is undated; availability before issuance not proven.',
                    'Equal-date first-event ties excluded; every same-day label excluded from history.',
                    '2025 was previously examined: this is an ablation, not a pristine held-out claim.',
                    'Unobserved votes and nonbinary ballots are outside this conditional population; no coverage guarantee.'], variants={})
    if args.identity == 'source-id':
        report['limitations'][0] = 'Only explicit voter_id and primary sponsor person_id are used; no text identity matching. Missing IDs abstain outside the modeled cohort.'
    for name, variant in variants.items():
        eligible = []
        for i in range(50):
            edge = i / 100
            m = metrics(validation, variant, edge)
            if m['called'] >= 100 and m['accuracy'] >= .95:
                eligible.append((m['called'], -edge, edge))
        edge = max(eligible)[2] if eligible else 1.0
        report['variants'][name] = dict(weights=variant, frozen_validation_edge=edge,
            validation=metrics(validation, variant, edge), test=metrics(test, variant, edge),
            test_all=metrics(test, variant, 0),
            test_bill_cluster_accuracy_interval_95=cluster_interval(test, variant, edge),
            observed_target_coverage_including_missing_ids=(metrics(test, variant, edge)['called'] / (len(test) + census['2025'].get('first_target_missing_identity_binary', 0))),
            history_slices={label: metrics([r for r in test if predicate(r['history'])], variant, edge)
                for label, predicate in [('no_prior_ballots', lambda n: n == 0), ('at_least_20_prior_ballots', lambda n: n >= 20)]},
            slices={venue: metrics([r for r in test if r['venue'] == venue], variant, edge)
                    for venue in ('floor', 'committee', 'unknown')})
        print(name, report['variants'][name], flush=True)
    args.output.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
