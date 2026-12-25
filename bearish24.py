"""P22 shadow. In-memory / JSON only. No orders, IO, API or credentials.
sold = BTC/ETH confirmed flat on this tick. t and source timestamps in ms.
next_funding MUST be the first upcoming settlement. All sizes in contracts.
Pass full current snapshots. Repeats never count as fresh confirmations.
"""
from decimal import Decimal as D
import math

COINS = 'BTC ETH ADA AVAX BCH DOT LINK LTC SOL XRP'.split()
FEE, SLIP, CAP = .001, .0005, 200
AGE, LAG = 2000, 100

def pos(v):
    try:
        x=float(v)
        return x if type(v)!=bool and 1e-15<=x<=1e15 else 0.
    except (ValueError, TypeError, OverflowError):return 0.

def fresh(t,u):
    return type(u)==int and u>0 and 0<=t-u<=AGE

def confirm(w,t,quotes,c):
    h=w.setdefault('h',[])
    if h and t-h[-1][0]>15000:
        h.clear()
        w['n']=0
    prices,stamps=[],[]
    for name in COINS:
        q=quotes.get(name) or {}
        b,a=pos(q.get('bid')),pos(q.get('ask'))
        u=q.get('ts')
        if not (fresh(t,u) and u>w['t'] and 0<b<a<=b*1.002 and
                pos(q.get('bid_size')) and pos(q.get('ask_size'))):
            h.clear()
            w['n']=0
            return 'spot_gap'
        prices.append((a+b)/2)
        stamps.append(u)
    if any(u<=v for u,v in zip(stamps,w.get('last',[]))):return 'waiting_next_spot'
    w['last']=stamps
    h.append([t,prices])
    while len(h)>1 and h[1][0]<=t-60000:h.pop(0)
    if t-h[0][0]<60000:return 'watching'
    ret=[a/b-1 for a,b in zip(prices,h[0][1])]
    i=COINS.index(c)
    if not (max(ret[:2])<=-.002 and sum(r<0 for r in ret)>=6 and
            -.025<ret[i]<=-.004 and prices[i]<h[-2][1][i]):
        w['n']=0
        return 'no_confirmation'
    if not w.get('n'):w['first']=t
    w['n']=w.get('n',0)+1
    return 'confirmed' if w['n']>=3 and t-w['first']>=2000 else 'confirming'

def levels(rows,ask):
    if not isinstance(rows,(tuple,list)):return []
    out=[]
    for row in rows[:5]:
        if not isinstance(row,(tuple,list)) or len(row)<2:return []
        p,n=pos(row[0]),pos(row[1])
        if not p or not n or (out and (p-out[-1][0])*(1 if ask else -1)<=0):return []
        out.append((p,n))
    return out

def sweep(rows,qty):
    n=D(str(qty))
    amount=D(0)
    for px,size in rows:
        z=min(n,D(str(size)))
        amount+=z*D(str(px))
        n-=z
        if n==0:return float(amount/D(str(qty)))
    return None

def valid(q,t):
    return (fresh(t,q.get('ts')) and fresh(t,q.get('mark_ts')) and
            pos(q.get('mark')) and pos(q.get('unit')))

def after(q,t):
    return min(q['ts'],q['mark_ts'])>=t+LAG

def setup(q,t,budget,o=None):
    due=q.get('next_funding')
    if not (valid(q,t) and type(due)==int and due>t+1200000):return
    u,lot,mn=[pos(q.get(k)) for k in ('unit','step','min')]
    bids,asks=levels(q.get('bids'),False),levels(q.get('asks'),True)
    if not (lot and mn and bids and asks):return
    b,a=bids[0][0],asks[0][0]
    if not b<a<=b*1.002 or abs(b/pos(q['mark'])-1)>.005:return
    step=D(str(lot))
    if o is None:
        qty=float(int(budget/(u*a*(1+FEE)*(1+SLIP)*lot))*step)
    else:
        qty=o['qty']
        if (u,lot,mn,due)!=(o['unit'],o['step'],o['min'],o['due']):return
    if not mn<=qty<=1e12 or D(str(qty))%step:return
    sell,buy=sweep(bids,qty),sweep(asks,qty)
    if not sell or not buy or buy*qty*u*(1+FEE)*(1+SLIP)>budget:return
    if sell*qty*u*(1-SLIP)<5:return
    return dict(t=t,qty=qty,unit=u,step=lot,min=mn,due=due,raw=sell)

def summary(s):
    ps=s.get('pos',{})
    stale=sum(p.get('float') is None for p in ps.values())
    reason=s.get('invalid') or s.get('why','wait_spot_exit')
    floating=None if stale or s.get('invalid') else sum(p['float'] for p in ps.values())
    realized=s.get('realized',0.)
    return dict(net=None if floating is None else realized+floating,realized=realized,
                floating=floating,stale=stale,held=len(ps),closed=s.get('closed',0),
                pending=sum('exit' in p for p in ps.values()),blocked=s.get('blocked',0),
                reason=reason,watching=len(s.get('watch',{})),gaps=s.get('gaps',0),
                dd=s.get('dd',0.),cost=None if s.get('invalid') else s.get('cost',0.),
                invalid=bool(s.get('invalid')))

def step(s,t_ms,quotes,swaps,sold):
    t=t_ms
    if type(t)!=int or t<0:raise ValueError('bad clock')
    if t<=s.get('t',-1) or s.get('invalid'):return []
    if not s:s.update(t=t,watch={},entry={},pos={},realized=0.,closed=0,blocked=0,cost=0.,peak=2000.,dd=0.,gaps=0)
    last=s['t']
    s['t']=t
    out=[]
    watch,entry,ps=s['watch'],s['entry'],s['pos']
    def emit(c,event,why,**kw):
        s['why']=why
        out.append(dict(symbol=c,t=t,event=event,reason=why,**kw))
    def freeze(c,reason):
        s['invalid']=reason
        entry.clear()
        watch.clear()
        emit(c,'invalid',reason)
        return out
    if t-last>15000 and ps:s['gaps']+=1
    for c,p in list(ps.items()):
        q=swaps.get(c) or {}
        due=q.get('next_funding')
        if type(due)==int and due>0:p['due']=min(due,p['due'])
        if t>=p['due']:return freeze(c,'unverified_funding')
        if (fresh(t,q.get('mark_ts')) and q['mark_ts']<p['last_mark'] or
            fresh(t,q.get('ts')) and q['ts']<p['last_book']):q={}
        mark=pos(q.get('mark')) if fresh(t,q.get('mark_ts')) else 0.
        if mark:p['last_mark']=q['mark_ts']
        if fresh(t,q.get('ts')):p['last_book']=q['ts']
        if mark>=p['price']*1.97:return freeze(c,'unverified_margin')
        asks=levels(q.get('asks'),True)
        bids=levels(q.get('bids'),False)
        ok=(valid(q,t) and pos(q['unit'])==p['unit'] and asks and
            (not bids or bids[0][0]<asks[0][0]))
        raw=sweep(asks,p['qty']) if ok else None
        size=p['qty']*p['unit']
        p['float']=p['proceeds']-raw*size*(1+SLIP)*(1+FEE) if raw else None
        if 'exit' not in p:
            r=1-mark/p['price'] if mark else 0.
            p['best']=max(p['best'],r)
            why=('funding_buffer' if p['due']-t<=300000 else 'timeout' if t-p['t']>=900000 else
                 'stop' if r<=-.03 else 'take' if r>=.05 else
                 'trail' if mark and p['best']>=.02 and p['best']-r>=.01 else '')
            if not why:continue
            p.update(exit=t,why=why)
            emit(c,'trigger',why)
        if not raw or (t>=p['exit']+LAG and not after(q,p['exit'])):
            if not p.get('blocked'):
                s['blocked']+=1
                p['blocked']=True
                emit(c,'blocked','no_fresh_cover')
        elif after(q,p['exit']):
            pnl=p['float']
            s['realized']+=pnl
            s['closed']+=1
            s['cost']+=size*raw*((1+SLIP)*(1+FEE)-1)
            emit(c,'exit',p['why'],decision=p['exit'],quote=q['ts'],price=raw*(1+SLIP),
                 qty=p['qty'],net=pnl,recovered=bool(p.get('blocked')))
            del ps[c]
    check=summary(s)['net']
    if check is not None and (check<=-60 or 2000+check<=s['peak']*.95):s['lock']=True
    if s.get('lock'):
        watch.clear();entry.clear();s['why']='risk_lock'
    hold=check is None or any('exit' in p for p in ps.values())
    if hold:
        entry.clear()
        watch.clear()
        s['why']='cover_or_price_pending'
    for c in (() if hold or s.get('lock') else COINS[:2]):
        if c in ps:continue
        if c in sold:
            entry.pop(c,None)
            watch[c]=dict(t=t)
            emit(c,'watch','spot_sold')
            continue
        budget=min(CAP,2000+s['realized']-sum(p['locked'] for p in ps.values()))
        q=swaps.get(c) or {}
        if c in entry:
            o=entry[c]
            if t-o['t']>2000:
                del entry[c]
                emit(c,'expired','entry_timeout')
            elif valid(q,t) and after(q,o['t']):
                del entry[c]
                p=setup(q,t,budget,o)
                if not p:
                    emit(c,'reject','book_budget_or_funding')
                    continue
                size=p['qty']*p['unit']
                sold_px=p['raw']*(1-SLIP)
                buy=sweep(levels(q['asks'],True),p['qty'])
                proceeds=sold_px*size*(1-FEE)
                p.update(price=sold_px,proceeds=proceeds,best=0.,locked=sold_px*size*(1+FEE),
                         last_mark=q['mark_ts'],last_book=q['ts'],
                         float=proceeds-buy*size*(1+SLIP)*(1+FEE))
                s['cost']+=p['raw']*size-proceeds
                ps[c]=p
                emit(c,'entry','confirmed',decision=o['t'],quote=q['ts'],qty=p['qty'],
                     price=sold_px,unit=p['unit'],locked=p['locked'])
        elif c in watch:
            if t-watch[c]['t']>900000:
                del watch[c]
                emit(c,'expired','window_end')
                continue
            s['why']=confirm(watch[c],t,quotes,c)
            if s['why']=='confirmed':
                o=setup(q,t,budget)
                if not o:s['why']='missing_swap_or_budget'
                else:
                    del watch[c]
                    entry[c]=o
                    emit(c,'intent','confirmed',qty=o['qty'])
    a=summary(s)
    if a['net'] is None:s['gaps']+=1
    else:
        equity=2000+a['net']
        s['peak']=max(equity,s['peak'])
        s['dd']=max(s['dd'],100*(1-equity/s['peak']))
    return out
