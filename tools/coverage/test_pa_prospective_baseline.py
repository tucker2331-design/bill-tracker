"""Fault tests for the research replay's information boundary; no source/network access."""
import copy
import unittest
from pa_prospective_baseline import replay, legislative_date


def event(eid, date, y):
    return dict(eid=eid, date=date, session=2025, chamber='lower', sponsor='PATRON',
                bill=eid, venue='committee', ballots={'MEMBER': y}, target=True)


class ReplayBoundary(unittest.TestCase):
    def test_source_timestamp_uses_pennsylvania_legislative_day(self):
        self.assertEqual(legislative_date('2025-02-04T01:00:00+00:00'), '2025-02-03')
        self.assertEqual(legislative_date('2025-02-04'), '2025-02-04')

    def test_same_day_labels_never_enter_one_another(self):
        rows = replay([event('a', '2025-01-01', 1), event('b', '2025-01-01', 0)])
        self.assertEqual(rows[0]['rates'], rows[1]['rates'])
        self.assertEqual(rows[0]['history'], 0)

    def test_future_outcome_cannot_change_earlier_features(self):
        original = [event('a', '2025-01-01', 1), event('b', '2025-01-02', 0), event('c', '2025-01-03', 0)]
        changed = copy.deepcopy(original)
        changed[-1]['ballots']['MEMBER'] = 1
        self.assertEqual(replay(original)[:2], replay(changed)[:2])

    def test_prior_day_becomes_history(self):
        rows = replay([event('a', '2025-01-01', 1), event('b', '2025-01-02', 0)])
        self.assertEqual(rows[1]['history'], 1)
        self.assertGreater(rows[1]['rates']['member'], .5)
        self.assertLess(rows[1]['rates']['member'], 1)


if __name__ == '__main__':
    unittest.main()
