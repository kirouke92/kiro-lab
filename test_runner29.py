import json,unittest,tempfile
from pathlib import Path
if __package__:
    from . import run29 as r
    from .test_observer29 import bar,T,tick,opened,init,step,H
else:
    import run29 as r
    from test_observer29 import bar,T,tick,opened,init,step,H

class Integrated(unittest.TestCase):
    def test_save_decision_before_fills(self):
        with tempfile.TemporaryDirectory() as d:
            ledger=r.store29.Ledger(Path(d)/'paper29.sqlite',T-2,init,r.model.resume)
            try:
                r.tick(ledger,T+1,{},{},bar(),T+2)
                self.assertFalse(ledger.s['hour'])
                r.tick(ledger,T+2,{},{},bar(),T+2)
                before,=ledger.db.execute('select payload from tape').fetchone()
                self.assertEqual(json.loads(before)[0][0]['prediction'],[-1,'BTC','slow_fall'])
                ledger.save(tick(ledger.s,T+140),{})
                self.assertEqual(before,ledger.db.execute('select payload from tape order by t limit 1').fetchone()[0])
            finally:ledger.close()
    def test_no_reuse_or_false_block(self):
        s,a=opened()
        tick(s,T+250,103)
        tick(s,T+351,103,ts=T+250)
        self.assertEqual((a['blocked'],a['closed']),(0,0))
        tick(s,T+500,103)
        self.assertEqual((a['blocked'],a['closed']),(0,1))
    def test_restart_cancels_old_intent(self):
        s=init(T-50)
        tick(s,T+10,sg=bar())
        r.model.resume(s,T+20)
        tick(s,T+500,sg=bar())
        self.assertFalse(s['books']['both']['pos'])
    def test_timeout(self):
        s,a=opened(1)
        s['t']=T+6*H
        tick(s,T+6*H+120,100.02)
        self.assertEqual(a['pos']['exit']['why'],'timeout')
    def test_incomplete_hour(self):
        s=init(T-1)
        end,rows=bar()
        rows[1].pop('XRP')
        tick(s,T+50,sg=(end,rows))
        self.assertFalse(s['books']['both']['intent'])
        tick(s,T+150,sg=bar())
        self.assertTrue(s['books']['both']['intent'])
    def test_pending_exit_still_pending_without_depth(self):
        s,a=opened(1)
        tick(s,T+400,97)
        tick(s,T+600,96,size=.001)
        tick(s,T+950,103,size=.001)
        self.assertIsNone(a['equity'])
        self.assertEqual(a['closed'],0)
        self.assertEqual(a['blocked'],1)
        self.assertEqual(a['pos']['exit']['why'],'stop')
        tick(s,T+1300,98)
        self.assertEqual(a['closed'],1)
        self.assertLess(a['realized'],0.)
