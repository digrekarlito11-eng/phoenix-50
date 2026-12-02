import unittest
import tempfile
from pathlib import Path
from durable import Store
from selector import Candle

class DurableTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.tmp.name)/'paper.db')
        self.s=Store(self.path,'binance')
        self.rows=[Candle(i*60,100+i) for i in range(1,22)]
    def tearDown(self):
        self.s.close()
        self.tmp.cleanup()
    def tick(self,now=1261,pair='BTC/USDT',quote=None):
        return self.s.tick(pair,now,now if quote is None else quote,121,121,self.rows)
    def test_restart(self):
        self.tick()
        before=self.s.snapshot()
        self.s.close()
        self.s=Store(self.path,'binance')
        self.assertEqual(before,self.s.snapshot())
    def test_kill_restart(self):
        self.s.kill()
        self.s.close()
        self.s=Store(self.path,'binance')
        self.tick()
        self.assertTrue(self.s.snapshot()['halted'])
        self.assertTrue(all(w['position'] is None for w in self.s.snapshot()['shadows']['BTC/USDT'].values()))
    def test_atomic_failure(self):
        before=self.s.snapshot()
        original=self.s.save
        def fail(s):
            original(s)
            raise RuntimeError('injected before commit')
        self.s.save=fail
        with self.assertRaises(RuntimeError): self.tick()
        self.assertEqual(before,self.s.snapshot())
        self.s.save=original
        self.tick()
    def test_replay_two_connections(self):
        other=Store(self.path,'binance')
        try:
            self.tick()
            with self.assertRaises(ValueError): other.tick('BTC/USDT',1261,1261,121,121,self.rows)
        finally: other.close()
    def test_stale(self):
        with self.assertRaises(ValueError): self.tick(1261,quote=1250)
        self.assertEqual(self.s.snapshot()['last'],-1)
    def test_future(self):
        with self.assertRaises(ValueError): self.tick(1261,quote=1262)
    def test_single_main(self):
        self.tick()
        self.tick(1262,'ETH/USDT')
        s=self.s.snapshot()
        self.assertEqual(s['main']['cash'],'50')
        self.assertEqual(len(s['shadows']),2)
    def test_exchange_binding(self):
        with self.assertRaises(ValueError): Store(self.path,'okx')
