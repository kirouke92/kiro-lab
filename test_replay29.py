"""Deterministic execution-clock tests using invented bars only."""
import unittest
if __package__:
    from . import replay29 as r
else:
    import replay29 as r


def row(hour, side=0, o=100, c=100):
    return hour*r.H, {'BTC': o}, {'BTC': c}, (side, 'BTC' if side else None, 'case')


class TestReplayClock(unittest.TestCase):
    def test_delay_and_costs(self):
        rows = [row(0,-1), row(1,0,200), row(2,0,100,101.5), row(3,0,115), row(4,0,98)]
        eq, trades, reasons, pos, pending, halt = r.replay(rows)
        self.assertEqual(trades[0][2:5], (2*r.H,4*r.H,'stop'))
        self.assertAlmostEqual(eq[-1], 2000 + 2 - .198 - .099 - .01)
        self.assertIsNone(pos)
        self.assertIsNone(pending)
        self.assertIsNone(halt)
        self.assertEqual(sum(reasons.values()), len(rows))

    def test_exit_not_filled_before_endpoint(self):
        rows = [row(0,1), row(1), row(2,0,100,98), row(3)]
        eq, trades, _, pos, pending, _ = r.replay(rows)
        self.assertLess(eq[-1], 2000)
        self.assertEqual(trades, [])
        self.assertEqual(pos[0], 1)
        self.assertEqual(pending[0], 4*r.H)

    def test_no_self_refill_or_flip(self):
        rows = [row(0,1), row(1), row(2,-1,100,98), row(3,-1), row(4,1), row(5,1),
                row(6), row(7,1), row(8), row(9)]
        _, trades, reasons, pos, _, _ = r.replay(rows)
        self.assertEqual(len(trades), 1)
        self.assertEqual(reasons.get('cooldown_or_same_trend'), 2)
        self.assertEqual(pos[-1], 9*r.H)

    def test_guard_after_recovery(self):
        rows = [row(0,1), row(1), row(2,0,100,39), row(3), row(4), row(5,-1),row(6),row(7)]
        eq, trades, _, pos, _, halt = r.replay(rows)
        self.assertEqual(halt, 3*r.H)
        self.assertEqual(len(trades), 1)
        self.assertIsNone(pos)
        self.assertGreater(eq[-1], 1940)

    def test_controls(self):
        rows = [row(0,-1), row(1), row(2), row(3)]
        for mode in ('cash','long_only'):
            eq, trades, _, pos, _, _ = r.replay(rows, mode=mode)
            self.assertEqual(eq, [2000]*5)
            self.assertFalse(trades)
            self.assertIsNone(pos)

    def test_no_gap_duplicate_or_same_bar(self):
        for t in (0,2):
            with self.assertRaises(ValueError):
                r.replay([row(0,1),row(t)])
        with self.assertRaises(ValueError):
            r.replay([row(0,1)], delay=0)

    def test_started_funding_blocks(self):
        for hours, cost in ((1,.01),(8,.01),(9,.02)):
            self.assertAlmostEqual(r.mark((-1,'BTC',100,0),100,hours,.001,.0005,.0001)[3],cost)
            self.assertEqual(r.mark((1,'BTC',100,0),100,hours,.001,.0005,.0001)[3],0)


if __name__ == '__main__':
    unittest.main()
