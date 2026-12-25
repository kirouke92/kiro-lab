"""Non-trading V2.9 observer. Pure transitions, amounts in USDT and base units."""
import math
from decimal import Decimal
if __package__:
    from .engine29 import H, FEE, SLIP, CARRY, decide
    from .feed29 import book
else:
    from engine29 import H, FEE, SLIP, CARRY, decide
    from feed29 import book

CAP = 2000.
WAIT = 300000

def empty():
    return dict(realized=0.,peak=CAP,dd=0.,equity=CAP,pos=None,intent=None,locked=False,
                seen=0,closed=0,blocked=0,fees=0.,slip=0.,carry=0.,last_side=0,until=0,
                unverified=False)

def init(t):
    return dict(since=t,t=t,revision='29.S1',boot=t,hour=0,frames=0,restarts=0,gaps=0,
                cash_control=CAP,books={k:empty() for k in ('both','long_only')})

def resume(s,t):
    if s['revision']!='29.S1' or t<=s['t'] or set(s['books'])!={'both','long_only'}:
        raise ValueError('inconsistent snapshot or clock')
    s['boot']=t
    s['t']=t
    s['restarts']+=1
    s['gaps']+=1
    for a in s['books'].values():
        a['intent']=None
        p=a['pos']
        if p:mark(a,None)
        if p and not p['exit']:
            p['exit']=dict(at=t,why='restart',blocked=False)

def vwap(levels,qty):
    total=0.
    remain=qty
    for px,size in levels:
        amount=min(size,remain)
        total+=amount*px
        remain-=amount
        if remain<=0:
            return total/qty
    return None

def quantity(q,side):
    # Cap both fee-inclusive cash and absolute notional, even on the worst level.
    step=Decimal(str(q.get('lot_base',0.000001)))
    maxpx=Decimal(str(q['asks'][-1][0]))*Decimal('1.0005')*Decimal('1.001')
    size=float((Decimal(100)/maxpx//step)*step)
    if size<=0 or size<q.get('min_base',0) or size*q['bids'][-1][0]<5:
        return None
    return size

def settle(p,px,t):
    raw=p['raw']
    side=p['side']
    qty=p['qty']
    gross=(px-raw)*qty*side
    slip=(raw+px)*qty*SLIP
    fees=(raw*(1+side*SLIP)+px*(1-side*SLIP))*qty*FEE
    carry=(qty*raw*CARRY*max(1,math.ceil((t-p['at'])/(8*H)))) if side<0 else 0.
    return dict(gross=gross,slip=slip,fees=fees,carry=carry,net=gross-slip-fees-carry)

def mark(a,value):
    a['equity']=value
    if value is None:return
    a['peak']=max(a['peak'],value)
    a['dd']=max(a['dd'],100*(1-value/a['peak']))
    if value<=max(CAP*.97,a['peak']*.95):
        a['locked']=True

def process(a,k,t,bar,signal,ready,quotes,gap,events):
    def emit(kind,**x):
        events.append(dict(account=k,action=kind,**x))
    p=a['pos']
    if p:
        side,c=p['side'],p['coin']
        q=quotes.get((side,c))
        px=None
        if q and q['ts']>p['quote']:
            p['quote']=q['ts']
            px=vwap(q['asks' if side<0 else 'bids'],p['qty'])
            if px is not None:
                p['valid']=q['ts']
                mark(a,CAP+a['realized']+settle(p,px,t)['net'])
                ret=side*(px/p['raw']-1)
                p['high']=max(p['high'],ret)
            else:
                mark(a,None)
        if not q or t-p['valid']>2000:mark(a,None)
        if side<0:
            if q:p['due']=min(p['due'],q['next_funding'])
            if t>=p['due'] and not a['unverified']:
                a['unverified']=a['locked']=True
                emit('funding_unverified')
        if p['exit']:
            x=p['exit']
            if t-x['at']<100:return
            if px is None or q['ts']<x['at']+100:
                if not x['blocked'] and (q is None or (q['ts']>=x['at']+100 and px is None) or t-x['at']>=2000):
                    x['blocked']=True
                    a['blocked']+=1
                    emit('await_exit',reason=x['why'])
                return
            cost=settle(p,px,t)
            a['realized']+=cost['net']
            for n in ('fees','slip','carry'):a[n]+=cost[n]
            a['closed']+=1
            a.update(pos=None,last_side=side,until=t+H)
            mark(a,CAP+a['realized'])
            emit('exit',coin=c,side=side,why=x['why'],trigger=x['at'],ts=q['ts'],raw=px,
                 qty=p['qty'],held_ms=t-p['at'],unverified=a['unverified'],**cost)
            return
        reason=None
        if a['locked']:reason='halt'
        elif gap or t-p['valid']>15000:reason='gap'
        elif side<0 and t>=p['due']-WAIT:reason='funding'
        elif px is not None and ret<=-.01+1e-12:reason='stop'
        elif px is not None and p['high']>=.006-1e-12 and ret<=p['high']*2/3+1e-12:reason='protect'
        elif bar and bar[0]>p['at'] and side*(bar[1][-1][c]-bar[1][-2][c])<0:reason='reversal'
        elif t>=p['at']+6*H:reason='timeout'
        if reason:
            p['exit']=dict(at=t,why=reason,blocked=False)
            emit('trigger',coin=c,side=side,why=reason,high=p['high'])
        return
    intent=a['intent']
    if intent:
        side,c=intent['side'],intent['coin']
        q=quotes.get((side,c))
        if gap or bar or a['locked'] or t-intent['at']>2000:
            a['intent']=None
            emit('cancel',reason='gap_or_expired')
            return
        if not q or q['ts']<intent['at']+100:return
        if side<0 and t+WAIT>=q['next_funding']:return
        if q['asks'][0][0]/q['bids'][0][0]-1>.002:return
        qty=quantity(q,side)
        if qty is None:return
        entry=vwap(q['asks' if side>0 else 'bids'],qty)
        opposite=vwap(q['bids' if side>0 else 'asks'],qty)
        if entry is None or opposite is None:return
        if side*(opposite/entry-1)<=-.01:return
        p=dict(raw=entry,qty=qty,coin=c,side=side,at=t,quote=q['ts'],valid=q['ts'],
               high=0.,exit=None,due=q.get('next_funding'))
        a.update(intent=None,pos=p)
        mark(a,CAP+a['realized']+settle(p,opposite,t)['net'])
        emit('enter',coin=c,side=side,raw=entry,qty=qty,trigger=intent['at'],ts=q['ts'])
        if a['locked']:
            p['exit']=dict(at=t,why='halt',blocked=False)
            emit('trigger',coin=c,side=side,why='halt')
        return
    if not bar:return
    side,c,why=signal
    if a['last_side'] and bar[0]>a['until']-H and why not in ('incomplete','shock') and side!=a['last_side']:
        a['last_side']=0
    if not ready:why='late_or_startup'
    elif a['locked']:why='halt'
    elif not side:pass
    elif side<0 and k=='long_only':why='control'
    elif t<a['until'] or a['last_side']==side:why='cooldown'
    else:
        a['intent']=dict(at=t,coin=c,side=side)
        emit('intent',coin=c,side=side,why=why)
        return
    emit('flat',why=why)

def step(s,t,spot,swap,bar=None):
    """bar is the return of feed29.hours. Only causal synchronized hourly inputs."""
    if type(t)!=int or t<=s['t']:raise ValueError('time order')
    events=[]
    gap=t-s['t']>15000
    if gap:
        s['gaps']+=1
        events.append(dict(action='clock_gap',elapsed=t-s['t']))
    quotes={(side,c):book(src,c,side,t) for side,src in ((1,spot),(-1,swap)) for c in ('BTC','ETH')}
    s.update(t=t,frames=s['frames']+1,available=sum(bool(v) for v in quotes.values()))
    ready=False
    signal=(0,None,'incomplete')
    if bar and bar[0]==t//H*H and bar[0]>s['hour']:
        signal=decide(bar[1])
        if signal[2]=='incomplete':bar=None
        else:
            if s['hour'] and bar[0]-s['hour']>H:
                events.append(dict(action='missing_hours',n=(bar[0]-s['hour'])//H-1))
                s['gaps']+=1
                gap=True
            s['hour']=bar[0]
            ready=not gap and s['boot']<bar[0] and t-bar[0]<=WAIT
            events.append(dict(action='decision',hour=bar[0],prediction=signal,ready=ready,closes=bar[1]))
    else:bar=None
    for k,a in s['books'].items():
        process(a,k,t,bar,signal,ready,quotes,gap,events)
    return events
