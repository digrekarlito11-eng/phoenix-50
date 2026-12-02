import unittest
from engine import signals

class EngineTests(unittest.TestCase):
    def run_signal(self, values, **kw):
        return signals(values, **({'age_seconds': 1, 'spread_bps': 2} | kw))
    def test_flat(self):
        self.assertEqual(set(self.run_signal([100]*21).values()), {'WAIT'})
    def test_short_history(self):
        self.assertEqual(set(self.run_signal([100]*20).values()), {'WAIT'})
    def test_stale(self):
        self.assertEqual(set(self.run_signal(list(range(100,121)), age_seconds=91).values()), {'WAIT'})
    def test_spread(self):
        self.assertEqual(set(self.run_signal(list(range(100,121)), spread_bps=11).values()), {'WAIT'})
    def test_uptrend(self):
        r=self.run_signal(list(range(100,121)))
        for name in ('momentum','trend','breakout'):
            self.assertEqual(r[name], 'LONG_CANDIDATE')
    def test_reversal(self):
        self.assertEqual(self.run_signal([100]*19+[90,91])['reversal'], 'LONG_CANDIDATE')
    def test_cost(self):
        self.assertEqual(set(self.run_signal(list(range(100,121)), fee_bps=5000).values()), {'WAIT'})
    def test_invalid(self):
        for x in (float('nan'),0,-1,float('inf')):
            with self.assertRaises(ValueError): self.run_signal([100]*20+[x])
    def test_negative_fee(self):
        with self.assertRaises(ValueError): self.run_signal([100]*21,fee_bps=-1)
    def test_deterministic(self):
        v=list(range(100,121)); self.assertEqual(self.run_signal(v),self.run_signal(v))

if __name__ == '__main__': unittest.main()
