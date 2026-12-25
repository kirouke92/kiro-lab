"""Offline boundary tests, synthetic prices only."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
if __package__:
    from .observer29 import init,resume,step,H,WAIT,settle,decide
    from .store29 import Ledger
else:
    from observer29 import init,resume,step,H,WAIT,settle,decide
    from store29 import Ledger

T=490000*H
def bar(side=-1,end=T):
    return end,[dict.fromkeys('BTC ETH SOL XRP ADA LINK AVAX LTC DOT BCH'.split(),100+side*i*.4) for i in range(4)]

def tick(s,t,px=100,sg=None,ts=None,size=300,due=None):
    ts=t if ts is None else ts
    q=dict(ts=ts,bids=[[px-.01*i,size] for i in range(5)],asks=[[px+.01+i*.01,size] for i in range(5)])
    f=dict(q,unit=.01,step=.1,min=.1,verified=t,mark=px,mark_ts=t,next_funding=due or T+8*H)
    return step(s,t,{'BTC':q},{'BTC':f},sg)

def opened(side=-1,due=None):
    s=init(T-100)
    tick(s,T+10,sg=bar(side))
    tick(s,T+110,due=due)
    assert s['books']['both']['pos']
    return s,s['books']['both']

class Observe(unittest.TestCase):
    def test_no_prefill_or_spurious_control(self):
        s=init(T-20)
        tick(s,T+1,sg=bar())
        tick(s,T+100)
        tick(s,T+101,ts=T)
        self.assertFalse(s['books']['both']['pos'])
        tick(s,T+102)
        a=s['books']['both']
        self.assertLessEqual(a['pos']['qty']*a['pos']['raw'],100.)
        self.assertTrue(a['equity']<2000)
        self.assertEqual(2000,s['books']['long_only']['equity'])
        self.assertEqual(-1,a['pos']['side'])
    def test_warmup(self):
        s=init(T)
        tick(s,T+5,sg=bar())
        tick(s,T+300,sg=bar())
        self.assertFalse(s['books']['both']['pos'] or s['books']['both']['intent'])
    def test_depth_and_expiry(self):
        s=init(T-30)
        tick(s,T+1,sg=bar())
        tick(s,T+200,size=.1)
        tick(s,T+2002)
        self.assertFalse(s['books']['both']['intent'] or s['books']['both']['pos'])
    def test_profit_exit(self):
        s,a=opened()
        tick(s,T+300,99)
        tick(s,T+400,99.5)
        self.assertEqual('protect',a['pos']['exit']['why'])
        self.assertFalse(a['closed'])
        tick(s,T+500,99.5,ts=T+400)
        tick(s,T+650,99.5,size=.01)
        self.assertEqual(1,a['blocked'])
        self.assertEqual(0,a['closed'])
        events=tick(s,T+700,99.51)
        self.assertGreater(a['realized'],0)
        self.assertAlmostEqual(events[0]['gross']-a['fees']-a['slip']-a['carry'],a['realized'])
        self.assertIsNone(a['pos'])
        self.assertEqual(a['until'],T+700+H)
    def test_stop_both_directions(self):
        for side in (1,-1):
            s,a=opened(side)
            tick(s,T+300,100-side*2)
            self.assertEqual('stop',a['pos']['exit']['why'])
            tick(s,T+450,100-side*2)
            self.assertLess(a['realized'],0)
            self.assertEqual(a['carry']>0,side<0)
            if side>0:self.assertEqual(a,s['books']['long_only'])
    def test_no_chase(self):
        s,a=opened()
        tick(s,T+300,102)
        tick(s,T+450,102)
        for n,side in enumerate((-1,-1,0,-1),1):
            s['t']=T+n*H-1
            tick(s,T+n*H+100,sg=bar(side,T+n*H))
            self.assertEqual(bool(a['intent']),n==4)
    def test_shock_and_missing(self):
        s=init(T-100)
        a=s['books']['both']
        a['last_side']=-1
        b=bar()
        b[1][0]['ETH']=150
        tick(s,T+1,sg=b)
        self.assertEqual(-1,a['last_side'])
        self.assertIsNone(a['intent'])
    def test_opposite_exits_without_reversing(self):
        s,a=opened()
        s['t']=T+H-30
        tick(s,T+H+5,sg=bar(1,T+H))
        self.assertEqual('reversal',a['pos']['exit']['why'])
        tick(s,T+H+200,sg=bar(1,T+H))
        self.assertFalse(a['pos'] or a['intent'])
    def test_stale_clock_gap(self):
        s,a=opened()
        step(s,T+16200,{},{})
        self.assertIsNone(a['equity'])
        self.assertEqual('gap',a['pos']['exit']['why'])
        self.assertEqual(0,a['closed'])
        tick(s,T+16350)
        self.assertEqual(1,a['closed'])
    def test_account_stop(self):
        s,a=opened()
        tick(s,T+300,180)
        self.assertTrue(a['locked'])
        self.assertEqual('halt',a['pos']['exit']['why'])
        tick(s,T+500,100)
        self.assertTrue(a['locked'])
    def test_funding(self):
        s,a=opened(due=T+WAIT+350)
        tick(s,T+360)
        self.assertEqual('funding',a['pos']['exit']['why'])
        tick(s,T+WAIT+500)
        self.assertTrue(a['locked'] and a['unverified'])
    def test_entry_blackout(self):
        s=init(T-1)
        tick(s,T+15,sg=bar())
        tick(s,T+130,due=T+1000)
        self.assertFalse(s['books']['both']['pos'])
    def test_restart(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'test.sqlite'
            l=Ledger(p,T-100,init,resume)
            l.save(tick(l.s,T+5,sg=bar()),{})
            l.save(tick(l.s,T+200),{})
            l.close()
            l=Ledger(p,T+240,init,resume)
            a=l.s['books']['both']
            self.assertEqual('restart',a['pos']['exit']['why'])
            l.save(tick(l.s,T+370),{})
            self.assertEqual(a['closed'],1)
            l.close()
    def test_dup(self):
        s,a=opened()
        with self.assertRaises(ValueError):tick(s,s['t'])
    def test_momentum(self):
        self.assertEqual(decide(bar()[1]),(-1,'BTC','slow_fall'))
        self.assertEqual(decide(bar(1)[1]),(1,'BTC','slow_rise'))
        x=bar(1)[1]
        for k in ('SOL','XRP','ADA','LINK','AVAX'):x[-1][k]=98
        self.assertEqual(decide(x)[2],'narrow')
    def test_short_fee_blocks(self):
        s,a=opened()
        p=a['pos']
        self.assertGreater(settle(p,100,T+8*H+111)['carry'],settle(p,100,T+8*H+110)['carry'])
if __name__=='__main__':unittest.main()
