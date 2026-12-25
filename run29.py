"""Shadow simulator driver. No exchange account, order transport, or API keys.
Only the explicit --observe mode enables a public, read-only price feed.
"""
from pathlib import Path
import json,signal,sys,threading,os,fcntl,http.client
if __package__:
    from . import observer29 as model,feed29,store29
else:
    import observer29 as model,feed29,store29
HERE=Path(__file__).resolve().parent

def tick(ledger,t,spot,swap,bar,received):
    s=ledger.s
    if t<=s['t']:return
    bar=bar if 0<received<=t else None
    try:
        events=model.step(s,t,spot,swap,bar)
        evidence={'spot':{},'swap':{},'hour_received':received}
        if events:
            for name,src in (('spot',spot),('swap',swap)):
                for coin in ('BTC','ETH'):
                    q=src.get(coin,{})
                    evidence[name][coin]={k:q[k] for k in ('ts','bids','asks','unit','step','min','mark','mark_ts','verified','next_funding') if k in q}
        ledger.save(events,evidence)
        return events
    except BaseException:
        ledger.failed=True
        raise

class HourCache:
    def __init__(self):
        self.last=(None,0)
    def update(self,doc,received):
        bar=feed29.hours(doc,received)
        self.last=(bar,received)
    def listen(self,bus,feed):
        while not bus.stop.is_set():
            try:
                old=self.last[0]
                if not old or old[0]<feed.clock()//model.H*model.H:
                    doc=feed.get('/live.json',True)
                    self.update(doc,feed.clock())
            except (ValueError,KeyError,TypeError,OSError,http.client.HTTPException):
                pass
            bus.stop.wait(5)

def observe():
    # Reuse archived code only, never import a live entry point or query old ledgers.
    try:
        import feed24 as feed
    except ModuleNotFoundError as err:
        if err.name!="feed24":raise
        import live24 as feed
    target=Path(os.environ['STATE_DIRECTORY'])
    if target.name!='kiro-shadow29' or not target.is_absolute():
        raise ValueError('dedicated paper state directory required')
    with (target/'observer.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ledger=store29.Ledger(target/'paper29.sqlite',feed.clock(),model.init,model.resume)
        bus=feed.Bus()
        hours=HourCache()
        for sig in (signal.SIGTERM,signal.SIGINT):
            signal.signal(sig,lambda *_:bus.stop.set())
        try:
            for fn in (bus.contracts,bus.stream,lambda:hours.listen(bus,feed)):
                threading.Thread(target=fn,daemon=True).start()
            while not bus.stop.is_set():
                bus.wake.wait(.25)
                bus.wake.clear()
                t,spot,swap,_=bus.read()
                tick(ledger,t,spot,swap,*hours.last)
        finally:
            bus.stop.set()
            ledger.close()

def check(path):
    doc=json.loads(Path(path).read_text())
    bar=feed29.hours(doc,doc['received'])
    return dict(end=bar[0],received=doc['received'],decision=model.decide(bar[1]),
                eligible_as_new=False,notice='archived hours only, no fills')

if __name__=='__main__':
    if sys.argv[1:]==['--observe']:observe()
    elif len(sys.argv)==3 and sys.argv[1]=='--check':print(json.dumps(check(sys.argv[2])))
    else:raise SystemExit('explicit --check PATH or --observe required')
