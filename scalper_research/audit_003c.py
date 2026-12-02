import tempfile, pathlib, unittest, subprocess, sys, os, json, time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from durable import Store
from selector import Candle

def tick(s,t,p=121,pair='BTC/USDT'):
    end=t//60*60
    return s.tick(pair,t,t,p,p,[Candle(end-60*(20-i),100+i) for i in range(21)])

class Adversarial(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=str(pathlib.Path(self.tmp.name)/'a.db')
        self.s=Store(self.path,'binance')
    def tearDown(self):
        self.s.close(); self.tmp.cleanup()
    def test_multi_database(self):
        other=Store(self.path+'.other','binance')
        try: self.assertLessEqual(Decimal(other.snapshot()['main']['cash'])+Decimal(self.s.snapshot()['main']['cash']),50)
        finally: other.close()
    def test_same_second_distinct_pairs(self):
        tick(self.s,1261)
        tick(self.s,1261,pair='ETH/USDT')
    def test_kill_shadow_positions(self):
        tick(self.s,1261); self.s.kill(); tick(self.s,1262)
        self.assertTrue(all(w['position'] is None for w in self.s.snapshot()['shadows']['BTC/USDT'].values()))
    def test_accounting(self):
        for i in range(100): tick(self.s,1261+i,121 if i%2==0 else 123)
        for w in [self.s.snapshot()['main'],*self.s.snapshot()['shadows']['BTC/USDT'].values()]:
            self.assertAlmostEqual(Decimal(w['cash']),Decimal(50)+sum(Decimal(j[2]) for j in w['journal']),places=20)
            self.assertGreaterEqual(Decimal(w['cash']),0)
    def test_concurrent_replay(self):
        def worker(_):
            s=Store(self.path,'binance')
            try:
                tick(s,1261); return True
            except ValueError: return False
            finally: s.close()
        with ThreadPoolExecutor(2) as pool: self.assertEqual(sum(pool.map(worker,range(2))),1)
    def test_crash_before_commit(self):
        before=self.s.snapshot()
        script="from durable import Store; import os,sys; s=Store(sys.argv[1],'binance'); s.db.execute('BEGIN IMMEDIATE'); x=s.snapshot(); x['halted']=True; s.save(x); os._exit(17)"
        r=subprocess.run([sys.executable,'-c',script,self.path])
        self.assertEqual(r.returncode,17); self.assertEqual(before,self.s.snapshot())
    def test_crash_after_commit(self):
        script="from durable import Store; import os,sys; s=Store(sys.argv[1],'binance'); s.kill(); os._exit(17)"
        r=subprocess.run([sys.executable,'-c',script,self.path])
        self.assertEqual(r.returncode,17); self.assertTrue(self.s.snapshot()['halted'])
    def test_restore_old_snapshot(self):
        old=self.s.snapshot(); self.s.kill()
        with self.s.tx(): self.s.save(old)
        self.assertTrue(self.s.snapshot()['halted'])

if __name__=='__main__': unittest.main()
