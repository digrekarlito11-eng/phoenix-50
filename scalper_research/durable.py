"""Offline SQLite snapshot ledger; one canonical database per exchange."""
import sqlite3
import json
from contextlib import contextmanager
from paper import Wallet, Position, D, price
from selector import AGENTS, Outcome, evaluate, select

PAIRS=('BTC/USDT','ETH/USDT')

def dump(w):
    p=w.position
    return dict(cash=str(w.cash),position=None if p is None else
        [p.agent,*map(str,(p.qty,p.entry,p.cost,p.stop,p.take))],
        outcomes=[list(vars(o).values()) for o in w.outcomes],
        journal=[[i,s,str(v),str(n)] for i,s,v,n in w.journal],
        halted=w.halted,last=w.last,day=w.day,baseline=str(w.baseline),peak=str(w.peak))

def load(scope,s):
    w=Wallet(scope)
    for k in ('cash','baseline','peak'): setattr(w,k,D(s[k]))
    for k in ('halted','last','day'): setattr(w,k,s[k])
    p=s['position']
    if p: w.position=Position(p[0],*map(D,p[1:]))
    w.outcomes=[Outcome(*o) for o in s['outcomes']]
    w.journal=[(i,a,D(v),D(n)) for i,a,v,n in s['journal']]
    return w

class Store:
    def __init__(self,path,exchange):
        if exchange not in ('binance','okx'): raise ValueError('exchange')
        self.exchange=exchange
        self.db=sqlite3.connect(path,timeout=5,isolation_level=None)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL)')
        with self.tx():
            row=self.db.execute('SELECT payload FROM state WHERE id=1').fetchone()
            if row is None:
                s=dict(exchange=exchange,active=None,halted=False,last=-1,
                    main=dump(Wallet(exchange+':main')),shadows={},clocks={})
                self.save(s)
            elif json.loads(row[0])['exchange']!=exchange: raise ValueError('exchange mismatch')

    @contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction: self.db.execute('ROLLBACK')
            raise

    def snapshot(self):
        return json.loads(self.db.execute('SELECT payload FROM state WHERE id=1').fetchone()[0])

    def save(self,s):
        self.db.execute('INSERT INTO state VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                        (json.dumps(s,allow_nan=False),))

    def kill(self):
        with self.tx():
            s=self.snapshot()
            s['halted']=True
            s['main']['halted']=True
            self.save(s)

    def tick(self,pair,now,quote_time,bid,ask,candles,interval=60):
        if pair not in PAIRS or type(now) is not int or type(quote_time) is not int or not 0<=now-quote_time<=5:
            raise ValueError('invalid or stale quote')
        bid,ask=price(bid),price(ask)
        if bid>ask: raise ValueError('crossed quote')
        candidates=evaluate(candles,now=now,interval=interval,spread_bps=float((ask-bid)/bid*10000))
        with self.tx():
            s=self.snapshot()
            if now<=s['last'] or quote_time<=s['clocks'].get(pair,-1): raise ValueError('replay')
            main=load(self.exchange+':main',s['main'])
            shadows={a:load(self.exchange+':'+pair+':'+a,s['shadows'].get(pair,{}).get(a,dump(Wallet('new')))) for a in AGENTS}
            allowed={a:('WAIT' if w.halted or w.equity(bid)<=w.peak*D('.90') else candidates[a]) for a,w in shadows.items()}
            chosen=select(allowed,[o for w in shadows.values() for o in w.outcomes],now=now)
            if s['active'] in (None,pair):
                main.tick(now,bid,ask,None if chosen=='WAIT' or s['halted'] else chosen)
                s['active']=pair if main.position else None
            for a,w in shadows.items():
                w.tick(now,bid,ask,a if allowed[a]=='LONG_CANDIDATE' and not s['halted'] else None)
            s['main']=dump(main)
            s['halted']=s['halted'] or main.halted
            s['shadows'][pair]={a:dump(w) for a,w in shadows.items()}
            s['last']=now
            s['clocks'][pair]=quote_time
            self.save(s)
            return chosen

    def close(self):
        self.db.close()
