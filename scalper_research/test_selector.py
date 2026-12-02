import unittest
from selector import Candle, Outcome, AGENTS, evaluate, select

class SelectorTests(unittest.TestCase):
    def setUp(self):
        self.now=1261
        self.rows=[Candle(i*60,100+i) for i in range(1,22)]
        self.candidates=dict.fromkeys(AGENTS,'LONG_CANDIDATE')
    def history(self, agent='trend', n=30, gain=.02):
        return [Outcome(str(i),agent,i,gain if i%2 else -.01) for i in range(n)]
    def test_valid(self):
        self.assertEqual(evaluate(self.rows,now=self.now,interval=60,spread_bps=2)['trend'],'LONG_CANDIDATE')
    def test_gap(self):
        with self.assertRaises(ValueError): evaluate(self.rows[:-2]+self.rows[-1:],now=self.now,interval=60,spread_bps=2)
    def test_duplicate(self):
        with self.assertRaises(ValueError): evaluate(self.rows+[self.rows[-1]],now=self.now,interval=60,spread_bps=2)
    def test_future(self):
        with self.assertRaises(ValueError): evaluate(self.rows,now=1200,interval=60,spread_bps=2)
    def test_cold_start(self):
        self.assertEqual(select(self.candidates,[],now=self.now),'WAIT')
    def test_selection(self):
        self.assertEqual(select(self.candidates,self.history(),now=self.now),'trend')
    def test_loss(self):
        self.assertEqual(select(self.candidates,self.history(gain=.005),now=self.now),'WAIT')
    def test_duplicate_trade(self):
        h=self.history()
        with self.assertRaises(ValueError): select(self.candidates,h+h,now=self.now)
    def test_future_trade(self):
        with self.assertRaises(ValueError): select(self.candidates,[Outcome('x','trend',self.now,.1)],now=self.now)
    def test_wait_signal(self):
        self.candidates['trend']='WAIT'
        self.assertEqual(select(self.candidates,self.history(),now=self.now),'WAIT')
