"""Independent, paper-only feed adapter. Input: localhost GET plus public market data.
No authentication, exchange accounts, private API, dashboard tokens or broker code.
"""
from pathlib import Path
import sys,os,http.client,json,threading,time,signal,sqlite3,math
from desk24 import step,public,pack,candles,new,PAIR,SYMS,H
from policy24 import positive
from bearish24 import levels

def clock():return time.time_ns()//1000000

def get(path,local=False):
    if local:
        if path!='/live.json':raise ValueError('local URL')
        con=http.client.HTTPConnection('127.0.0.1',8795,timeout=3)
    else:
        if not path.startswith(('/api/v5/public/','/api/v5/market/books?')):raise ValueError('non-public route')
        con=http.client.HTTPSConnection('www.okx.com',timeout=5)
    try:
        con.request('GET',path,headers={'Accept':'application/json','User-Agent':'KIRO-paper/2.4'})
        r=con.getresponse()
        if r.status!=200:raise ValueError('source unavailable')
        data=json.loads(r.read(1500000))
        if local:return data
        if data['code']!='0' or len(data['data'])!=1:raise ValueError('bad feed')
        return data['data'][0]
    finally:con.close()

def spec(c):
    if c not in PAIR:raise ValueError('pair')
    i=c+'-USDT-SWAP'
    v=get('/api/v5/public/instruments?instType=SWAP&instId='+i)
    if v['state']!='live' or v['instId']!=i or v['ctType']!='linear' or v['ctValCcy']!=c or v['settleCcy']!='USDT':raise ValueError('instrument')
    if float(v.get('ctMult') or 1)!=1:raise ValueError('multiplier')
    x=dict(unit=float(v['ctVal']),step=float(v['lotSz']),min=float(v['minSz']))
    if not all(positive(r) for r in x.values()):raise ValueError('spec')
    return x

class Bus:
    def __init__(self):
        self.stop=threading.Event();self.wake=threading.Event()
        self.lock=threading.Lock()
        self.spot={};self.swap={c:{} for c in PAIR}
        self.hour=None;self.frames=0
    def put(self,inst,channel,row,now):
        c=inst.split('-')[0]
        is_swap=c in PAIR and inst==c+'-USDT-SWAP'
        if not is_swap and not (c in SYMS and inst==c+'-USDT'):return
        if row.get('instId',inst)!=inst:return
        ts=int(row['ts'])
        if not 0<=now-ts<=2000:return
        if channel=='books5':
            b,a=levels(row.get('bids'),False),levels(row.get('asks'),True)
            if b and a and b[0][0]>=a[0][0]:b,a=[],[]
            part=dict(ts=ts,bids=b,asks=a);key='ts'
        elif is_swap and channel=='mark-price':
            m=float(row['markPx'])
            if not positive(m):return
            part=dict(mark=m,mark_ts=ts);key='mark_ts'
        else:return
        with self.lock:
            data=(self.swap if is_swap else self.spot).setdefault(c,{})
            if ts<=data.get(key,0):return
            data.update(part);self.frames+=1
            if c in PAIR:self.wake.set()
    def stream(self):
        delay=2
        while not self.stop.is_set():
            try:
                from websockets.sync.client import connect
                subs=[dict(channel='books5',instId=c+'-USDT') for c in SYMS]
                subs+=[dict(channel=kind,instId=c+'-USDT-SWAP') for c in PAIR for kind in ('books5','mark-price')]
                with connect('wss://ws.okx.com/ws/v5/public',proxy=None,compression=None,
                      open_timeout=8,close_timeout=2,ping_interval=16,ping_timeout=9,max_size=131072) as ws:
                    ws.send(pack(dict(op='subscribe',args=subs)))
                    start=time.monotonic()
                    while not self.stop.is_set():
                        m=json.loads(ws.recv(timeout=12))
                        if m.get('event')=='error':raise ValueError('ws subscribe')
                        for item in m.get('data',[]):self.put(m['arg']['instId'],m['arg']['channel'],item,clock())
                        if time.monotonic()-start>40:delay=2
            except Exception:
                self.stop.wait(delay);delay=min(delay*2,60)
    def fallback(self):
        # A degraded connection refreshes spot for the two traded assets only.
        while not self.stop.wait(1.5):
            for c in PAIR:
                if clock()-self.spot.get(c,{}).get('ts',0)<1800:continue
                try:
                    i=c+'-USDT'
                    d=get('/api/v5/market/books?instId='+i+'&sz=5')
                    self.put(i,'books5',d,clock())
                except Exception:self.stop.wait(1)
    def hours(self):
        while not self.stop.is_set():
            try:
                if not self.hour or self.hour['end']<clock()//H*H:
                    d=get('/live.json',True)
                    a=candles(d,clock())
                    with self.lock:self.hour=a
            except Exception:pass
            self.stop.wait(5)
    def contracts(self):
        while not self.stop.is_set():
            for c in PAIR:
                try:
                    conf=spec(c)
                    f=get('/api/v5/public/funding-rate?instId='+c+'-USDT-SWAP')
                    if f['instId']!=c+'-USDT-SWAP':raise ValueError('funding')
                    now=clock()
                    if not 0<=now-int(f['ts'])<180000:raise ValueError('old funding')
                    due=int(f['fundingTime'])
                    if not now<due<=now+86400000:raise ValueError('unverified funding')
                    with self.lock:self.swap[c].update(conf,next_funding=due,verified=now)
                except Exception:pass
            self.stop.wait(90)
    def read(self):
        with self.lock:
            t=clock()
            s={c:q.copy() for c,q in self.spot.items()};w={c:q.copy() for c,q in self.swap.items()}
            for q in w.values():
                if t-q.get('verified',0)>300000:q.pop('next_funding',None)
            return t,s,w,self.hour
class Ledger:
    def __init__(self,folder):
        self.db=sqlite3.connect(Path(folder)/'paper24.sqlite',timeout=5)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript("""CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY,body TEXT);
          CREATE TABLE IF NOT EXISTS tape(t INTEGER PRIMARY KEY,payload BLOB NOT NULL);
          CREATE TABLE IF NOT EXISTS minute(m INTEGER PRIMARY KEY,body TEXT);""")
        r=self.db.execute('select body from state where id=1').fetchone()
        self.s=json.loads(r[0]) if r else new(clock())
        if self.s['schema']!=24:raise ValueError('ledger version')
        self.last=0;self.m=-1
        if r:
            # The next pre-restart intention must not get filled after a process boundary.
            for a in self.s['accounts'].values():
                a['skipped']+=len(a['intent'])
                a['intent'].clear()
            for key in ('entry','watch'):self.s['short'].get(key,{}).clear()
            self.s['gaps']+=1
    def on(self,t,s,w,bar):
        if t<=self.s['t']:return
        events=step(self.s,t,s,w,bar)
        if not events and t-self.last<2000:return
        with self.db:
            if events:
                self.db.execute('INSERT INTO tape VALUES(?,?)',(t,pack([events,s,w])))
            if t//60000!=self.m:
                self.m=t//60000
                self.db.execute('INSERT OR IGNORE INTO minute VALUES(?,?)',(self.m,pack(public(self.s))))
            self.db.execute('INSERT OR REPLACE INTO state VALUES(1,?)',(pack(self.s),))
        self.last=t
    def close(self):
        with self.db:self.db.execute('INSERT OR REPLACE INTO state VALUES(1,?)',(pack(self.s),))
        self.db.close()

def publish(folder,s):
    # Local bounded file read by the existing authenticated publisher.
    doc=public(s)
    body=pack(doc)
    if len(body)>4096:raise ValueError('snapshot size')
    p=Path(folder)/'snapshot.tmp'
    p.write_text(body,encoding='ascii')
    p.replace(Path(folder)/'public.json')

def main():
    ledger=Ledger(os.environ['STATE_DIRECTORY'])
    b=Bus()
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:b.stop.set())
    for fn in (b.hours,b.contracts,b.stream,b.fallback):threading.Thread(target=fn,daemon=True).start()
    last=0
    while not b.stop.is_set():
        b.wake.wait(.25);b.wake.clear()
        t,s,w,a=b.read()
        ledger.on(t,s,w,a)
        if t-last>=2000 and ledger.s['t']==t:
            publish(os.environ['RUNTIME_DIRECTORY'],ledger.s);last=t
    ledger.close()
if __name__=='__main__':main()
