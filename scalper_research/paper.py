"""Single-process offline paper ledger. No network or live order interface."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from selector import AGENTS, Outcome, select

D = Decimal
FEE = D('0.001')
SLIP = D('0.0002')
STOP = D('0.005')
TAKE = D('0.01')

def price(x):
    v = D(str(x))
    if not v.is_finite() or v <= 0:
        raise ValueError('invalid price')
    return v

@dataclass(frozen=True)
class Position:
    agent: str
    qty: Decimal
    entry: Decimal
    cost: Decimal
    stop: Decimal
    take: Decimal

class Wallet:
    def __init__(self, scope):
        self.scope = scope
        self.cash = D('50')
        self.position = None
        self.outcomes = []
        self.journal = []
        self.halted = False
        self.last = -1
        self.day = None
        self.baseline = self.cash
        self.peak = self.cash

    def kill(self):
        self.halted = True

    def equity(self, bid):
        return self.cash + (self.position.qty * bid * (1-SLIP)*(1-FEE) if self.position else 0)

    def tick(self, now, bid, ask, agent=None):
        bid, ask = price(bid), price(ask)
        if type(now) is not int or now < 0 or now <= self.last or bid > ask:
            raise ValueError('invalid quote or clock')
        if agent is not None and agent not in AGENTS:
            raise ValueError('invalid agent')
        self.last = now
        equity = self.equity(bid)
        if self.day != now//86400:
            self.day = now//86400
            self.baseline = equity
        self.peak = max(self.peak, equity)
        if equity <= self.baseline*D('.98') or equity <= self.peak*D('.90'):
            self.kill()
        p = self.position
        if p:
            if self.halted or bid <= p.stop or bid >= p.take:
                proceeds = p.qty*bid*(1-SLIP)*(1-FEE)
                pnl = proceeds-p.cost
                self.cash += proceeds
                self.position = None
                ident = f'{self.scope}:{now}'
                self.journal.append((ident,'SELL',proceeds,pnl))
                self.outcomes.append(Outcome(ident,p.agent,now,float(pnl/p.cost)))
            return
        if self.halted or agent is None or (ask-bid)/bid > D('.001'):
            return
        entry = ask*(1+SLIP)
        stop = entry*(1-STOP)
        unit_cost = entry*(1+FEE)
        unit_loss = unit_cost-stop*(1-SLIP)*(1-FEE)
        qty = min(self.cash/unit_cost,self.cash*D('.0025')/unit_loss)
        qty = qty.quantize(D('.00000001'),rounding=ROUND_DOWN)
        cost = qty*unit_cost
        if qty <= 0 or qty*entry < D('5') or bid <= stop:
            return
        self.cash -= cost
        self.position = Position(agent,qty,entry,cost,stop,entry*(1+TAKE))
        self.journal.append((f'{self.scope}:{now}','BUY',-cost,D(0)))

class Lab:
    def __init__(self, exchange, pair):
        if exchange not in ('binance','okx') or pair not in ('BTC/USDT','ETH/USDT'):
            raise ValueError('invalid scope')
        self.scope = exchange+':'+pair
        self.wallet = Wallet(self.scope+':selected')
        self.shadows = {a:Wallet(self.scope+':'+a) for a in AGENTS}
        self.last = -1

    def tick(self, now, bid, ask, candidates):
        bid, ask = price(bid), price(ask)
        if type(now) is not int or now < 0 or now <= self.last or bid > ask:
            raise ValueError('invalid quote or clock')
        history = [o for w in self.shadows.values() for o in w.outcomes]
        allowed = dict(candidates)
        for a,w in self.shadows.items():
            if w.halted:
                allowed[a] = 'WAIT'
        chosen = select(allowed,history,now=now)
        self.wallet.tick(now,bid,ask,None if chosen=='WAIT' else chosen)
        for a,w in self.shadows.items():
            w.tick(now,bid,ask,a if allowed[a]=='LONG_CANDIDATE' else None)
        self.last = now
        return chosen
