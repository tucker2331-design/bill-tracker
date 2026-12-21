"""Exploratory selective-coverage audit on cached venue-fixed predictions.

No training, fetching, publishing, or edits to frozen artifacts. 2026 has already
been examined repeatedly: results are retrospective diagnostics, not a new test.
Cutoffs are chosen on 2025 only, then applied unchanged to 2026. Error intervals
resample whole bills; ballots from one bill are not independent observations.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import pickle
import numpy as np


def metrics(p, y, keys, threshold, seed=20261220):
    called = np.abs(p - .5) >= threshold
    wrong = (p >= .5) != (y == 1)
    counts = collections.defaultdict(lambda: [0, 0])
    for key, call, err in zip(keys, called, wrong):
        counts[key[0]][0] += int(call)
        counts[key[0]][1] += int(call and err)
    vals = np.array(list(counts.values()), dtype=float)
    rng = np.random.default_rng(seed)
    rates = []
    for _ in range(1000):
        n, e = vals[rng.integers(0, len(vals), len(vals))].sum(axis=0)
        if n:
            rates.append(float(e / n))
    return {'ballots': len(y), 'called': int(called.sum()), 'wrong_calls': int((called & wrong).sum()),
            'accuracy_when_called': float(1 - wrong[called].mean()) if called.any() else None,
            'coverage': float(called.mean()), 'bill_cluster_error_interval_95': list(np.quantile(rates, [.025, .975])) if rates else None}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('cache', type=Path); ap.add_argument('output', type=Path)
    args = ap.parse_args()
    predictions = pickle.loads((args.cache / 'armC_venuefix.pkl').read_bytes())
    rows = pickle.loads((args.cache / 'fv_rows_venuefix.pkl').read_bytes())
    truth = {}
    for r in rows:
        if r['yr'] not in (2025, 2026) or r['y'] < 0:
            continue
        key = (tuple(r['bill']), r['who'])
        if key in truth:
            raise ValueError(f'duplicate ballot key: {key}')
        truth[key] = int(r['y'])
    data = {}
    for split, yr in [('confirm', 2025), ('repeat', 2026)]:
        d = predictions[split]; keys = [(tuple(k[0]), k[1]) for k in d['keys']]
        if len(keys) != len(set(keys)):
            raise ValueError('duplicate prediction keys')
        p = np.array(d['p']); y = np.array([truth[k] for k in keys])
        if len(p) != len(y) or not np.isfinite(p).all() or (p < 0).any() or (p > 1).any():
            raise ValueError('invalid prediction array')
        data[yr] = (p, y, keys)
    calp, caly, _ = data[2025]
    conf, wrong = np.abs(calp - .5), (calp >= .5) != (caly == 1)
    strategies = [('frozen_edge', .31)]
    for risk in (.05, .10, .19):
        valid = []
        for t in np.linspace(.49, .0, 50):
            selected = conf >= t
            if selected.sum() >= 100 and wrong[selected].mean() <= risk:
                valid.append(float(t))
        strategies.append((f'2025_empirical_risk_{risk}', min(valid) if valid else 1.0))
    report = {'status': 'exploratory_retrospective_only', 'selection_year': 2025, 'evaluation_year': 2026,
              'scope': 'Cached corrected-venue arm C; no new model or source collection; no confidence guarantee claimed',
              'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'strategies': []}
    for name, threshold in strategies:
        item = {'name': name, 'threshold': threshold, 'years': {str(yr): metrics(*d, threshold) for yr, d in data.items()}}
        report['strategies'].append(item)
        print(name, threshold, item['years'], flush=True)
        args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
