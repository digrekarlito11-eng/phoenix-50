import unittest
from decimal import Decimal as D
from paper import Wallet, Lab
from selector import AGENTS

class PaperTests(unittest.TestCase):
    def setUp(self):
        self.w=Wallet('test')
    def buy(self):
        self.w.tick(1,100,100,'trend')
        self.assertIsNotNone(self.w.position)
    def test_initial(self):
        self.assertEqual(self.w.cash,D(50))
    def test_profit(self):
        self.buy()
        self.w.tick(2,102,102)
        self.assertGreater(self.w.cash,D(50))
        self.assertEqual(len(self.w.outcomes),1)
    def test_stop(self):
        self.buy()
        self.w.tick(2,99,99)
        self.assertLess(self.w.cash,D(50))
        self.assertIsNone(self.w.position)
    def test_accounting(self):
        self.buy()
        self.w.tick(2,102,102)
        self.assertEqual(self.w.cash,D(50)+sum(x[2] for x in self.w.journal))
    def test_kill(self):
        self.buy()
        self.w.kill()
        self.w.tick(2,100,100,'trend')
        self.w.tick(3,100,100,'trend')
        self.assertIsNone(self.w.position)
    def test_duplicate(self):
        self.buy()
        with self.assertRaises(ValueError): self.w.tick(1,100,100)
    def test_spread(self):
        self.w.tick(1,100,101,'trend')
        self.assertIsNone(self.w.position)
    def test_bad_quote(self):
        with self.assertRaises(ValueError): self.w.tick(1,101,100)
        self.assertEqual(self.w.last,-1)
    def test_gap_loss(self):
        self.buy()
        self.w.tick(2,50,50)
        self.assertTrue(self.w.halted)
    def test_shadow_cold_start(self):
        lab=Lab('binance','BTC/USDT')
        self.assertEqual(lab.tick(1,100,100,dict.fromkeys(AGENTS,'LONG_CANDIDATE')),'WAIT')
        self.assertIsNone(lab.wallet.position)
        self.assertTrue(all(w.position for w in lab.shadows.values()))
    def test_isolation(self):
        a,b=Lab('binance','BTC/USDT'),Lab('okx','BTC/USDT')
        a.tick(1,100,100,dict.fromkeys(AGENTS,'LONG_CANDIDATE'))
        self.assertTrue(all(w.cash==50 for w in b.shadows.values()))
