"""Inventory owner-provided Open States ZIPs without extracting files or contacting a source.

Counts observed export coverage, not completeness against the legislature. Never infers
committee venue from motion prose or turns absent itemized ballots into negative votes.
"""
import argparse
import ast
import collections
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile


def rows(z, suffix):
    names = [n for n in z.namelist() if n.endswith('_' + suffix + '.csv')]
    if len(names) > 1:
        raise ValueError(f'ambiguous {suffix}: {names}')
    if not names:
        return
    with z.open(names[0]) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))


def census(path):
    with zipfile.ZipFile(path) as z:
        readme = z.read('README').decode('utf-8')
        bills = {r['id']: r for r in rows(z, 'bills')}
        orgs = {r['id']: r for r in rows(z, 'organizations')}
        votes = {r['id']: r for r in rows(z, 'votes')}
        per_vote = collections.Counter()
        options = collections.Counter()
        orphan_ballots = missing_voter = duplicate_ballots = 0
        seen = set()
        for r in rows(z, 'vote_people'):
            vid = r['vote_event_id']
            orphan_ballots += vid not in votes
            per_vote[vid] += 1
            options[r['option']] += 1
            missing_voter += not bool(r['voter_id'])
            key = (vid, r['voter_id'] or r['voter_name'])
            duplicate_ballots += key in seen
            seen.add(key)
        venue = collections.Counter()
        bills_voted = set()
        missing_org = missing_bill = no_date = 0
        for r in votes.values():
            org = orgs.get(r['organization_id'])
            cls = org.get('classification') if org else 'unknown_export_organization'
            venue[cls] += 1
            missing_org += org is None
            missing_bill += bool(r['bill_id']) and r['bill_id'] not in bills
            no_date += not bool(r['start_date'])
            if r['bill_id'] in bills:
                bills_voted.add(r['bill_id'])
        action_bills = set()
        action_classes = collections.Counter()
        for r in rows(z, 'bill_actions'):
            action_bills.add(r['bill_id'])
            for cls in ast.literal_eval(r['classification'] or '[]'):
                action_classes[cls] += 1
        sponsor_sample = next(rows(z, 'bill_sponsorships'), {})
        return {
            'archive': path.name, 'sha256': hashlib.file_digest(path.open('rb'), 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(path.read_bytes()).hexdigest(),
            'export_readme': readme.strip(), 'bills': len(bills), 'bills_with_actions': len(set(bills) & action_bills),
            'bills_with_exported_votes': len(bills_voted), 'vote_events': len(votes),
            'votes_with_itemized_ballots': sum(per_vote[v] > 0 for v in votes),
            'member_ballots': sum(options.values()), 'ballot_options': dict(options),
            'ballots_without_voter_id': missing_voter, 'duplicate_vote_member_keys': duplicate_ballots,
            'orphan_ballots': orphan_ballots, 'vote_events_unknown_bill': missing_bill,
            'vote_events_unknown_organization': missing_org, 'vote_events_without_date': no_date,
            'venue_by_exported_organization_classification': dict(venue),
            'action_classifications': dict(action_classes), 'sponsorship_fields': sorted(sponsor_sample),
            'committee_venue_known': any(o.get('classification') == 'committee' for o in orgs.values()),
            'interpretation': 'Export census only. No claim of official completeness or prediction quality. Current biennium is censored; missing vote venues stay unknown.',
        }


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('directory', type=Path); ap.add_argument('output', type=Path)
    args = ap.parse_args()
    files = sorted(args.directory.glob('PA_*.zip'))
    if not files:
        raise SystemExit('No owner-provided PA ZIPs found; nothing fetched')
    report = {'method': 'Local read-only ZIP census; no network, no source extraction, no prediction training', 'sessions': []}
    for p in files:
        item = census(p); report['sessions'].append(item)
        print(p.name, item['bills'], 'bills;', item['vote_events'], 'votes;', item['member_ballots'], 'ballots', flush=True)
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
