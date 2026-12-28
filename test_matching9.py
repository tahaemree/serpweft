"""All eligibility graphs for three treatments and three controls."""

import itertools
import unittest
from gsc_study import _optimal_controls


class Assignment(unittest.TestCase):
    def test_rectangular(self):
        self.assertEqual(
            _optimal_controls([[0.02, 0.15], [0.153, None], [None, None]]), {0: 1, 1: 0}
        )
        self.assertEqual(_optimal_controls([[None, 0.12, 0.01]]), {0: 2})
        self.assertEqual(_optimal_controls([[]]), {})


def case(mask):
    def compare(self):
        costs = [
            [
                ((i + 2) * (j + 3) % 11) / 100 if mask & (1 << (3 * i + j)) else None
                for j in range(3)
            ]
            for i in range(3)
        ]
        actual = _optimal_controls(costs)
        self.assertEqual(len(set(actual.values())), len(actual))

        def score(values):
            valid = [v for v in values if v is not None]
            return (-len(valid), round(sum(valid), 8))

        oracle = min(
            score([costs[i][j] for i, j in enumerate(p)])
            for p in itertools.permutations(range(3))
        )
        self.assertEqual(score([costs[i][j] for i, j in actual.items()]), oracle)

    return compare


for mask in range(512):
    setattr(Assignment, f"test_eligibility_{mask:09b}", case(mask))
