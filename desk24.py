"""Forward-only, isolated paper ledger. No broker or network. MYT is UTC +8."""
from policy24 import SYMS,PAIR,analysis,exit_reason,positive,target
import bearish24 as short
import json,math,sqlite3
from decimal import Decimal
H=3600000
FEE=.001
SLIP=.0005
MODES=('hour','v21','v23','v24')
def pack(v):return json.dumps(v,allow_nan=False,separators=(',',':'))

def candles(data,t):
    rows=data['candles']
    end=t//H*H
    prices={}
    for c in SYMS:
        a=rows[c][-49:]
        if len(a)!=49 or any(len(row)<5 or row[0]!=end-(49-i)*H for i,row in enumerate(a)):
            raise ValueError('incomplete or unsynchronized hour')
        prices[c]=[row[4] for row in a]
    return {'end':end,'a':analysis(prices),'closes':{c:v[-1] for c,v in prices.items()}}

def books(raw,t):
    best={};clean={}
    for c in SYMS:
        q=raw.get(c) or {}
        if type(q.get('ts'))!=int or not 0<=t-q['ts']<=2000:continue
        b,a=short.levels(q.get('bids'),False),short.levels(q.get('asks'),True)
        if b and a and b[0][0]>=a[0][0]:continue
        if b:
            clean[c]=dict(ts=q['ts'],bids=b,asks=a)
        if b and a:
            best[c]=dict(ts=q['ts'],bid=b[0][0],ask=a[0][0],bid_size=b[0][1],ask_size=a[0][1])
    return best,clean

def new(t):
    return dict(schema=24,started=t,t=0,hour=0,ready=0,gaps=0,meta={},scans=0,paired=0,reason='warmup',
        accounts={k:dict(pos={},intent={},closed=0,realized=0.,dd=0.,peak=2000.,blocked=0,cost=0.,
             skipped=0,last_exit={},max_used=0.,lock=False,top=0.,episode=0.,reduced=False) for k in MODES},
        short={},last=[],stamps={},invalid=False)

def mark(b,qs):
    f=used=stale=0.
    for c,p in b['pos'].items():
        q=qs.get(c)
        raw=short.sweep(q['bids'],p['qty']) if q else None
        if raw:f+=raw*p['qty']*(1-SLIP)*(1-FEE)-p['basis']
        else:stale+=1
        used+=p['basis']
    b.update(used=used,stale=int(stale),floating=None if stale else f,
             net=None if stale else f+b['realized'],max_used=max(used,b['max_used']))
    if not stale:
        eq=2000+b['net']
        b['peak']=max(b['peak'],eq)
        b['dd']=max(b['dd'],100*(1-eq/b['peak']))
        if b['net']<=-60 or b['dd']>=5:b['lock']=True

def buy(q,cap):
    a=q.get('asks')
    if not a or not q['bids'] or a[0][0]>1.002*q['bids'][0][0]:return
    left=cap/((1+FEE)*(1+SLIP))
    qty=0.
    for px,n in a:
        take=min(n,left/px)
        qty+=take;left-=take*px
        if left<1e-9:break
    if left>1e-7:return
    qty=math.floor(qty*1e6)/1e6
    if qty<=0:return
    raw=short.sweep(a,qty)
    if not raw or qty*raw<5 or not short.sweep(q['bids'],qty):return
    price=raw*(1+SLIP)
    basis=price*qty*(1+FEE)
    if basis>cap+1e-9:return
    return dict(qty=qty,entry=price,peak=price,basis=basis,opening=basis-qty*raw)

def step(s,t,spot,swap,bar=None):
    if type(t)!=int or t<=s['t']:raise ValueError('clock')
    if s['t'] and t-s['t']>5000:s['gaps']+=1
    s['t']=t
    q0,q=books(spot,t)
    # A bid can mark the position within its TTL; only a new source event can fill it.
    fresh={c for c,w in q.items() if w['ts']>s['stamps'].get(c,0)}
    for c in list(q):
        if c not in fresh and (q[c]['ts']<s['stamps'].get(c,0) or s.get('prior',{}).get(c)!=pack(q[c])):
            del q[c];q0.pop(c,None)
    for c in fresh:
        s['stamps'][c]=q[c]['ts'];s.setdefault('prior',{})[c]=pack(q[c])
    s['ready']=len(q0)
    s['paired']=sum(bool(short.valid(swap.get(c,{}),t)) and
        swap[c].get('next_funding',0)>t and bool(swap[c].get('bids')) and bool(swap[c].get('asks')) for c in PAIR)
    s['scans']+=1
    events=[];sold=[]
    def event(k,c,ev,why,**fields):
        events.append(dict(t=t,version=k,symbol=c,event=ev,reason=why,**fields))
    newbar=bar and bar['end']>s['hour'] and bar['end']==t//H*H
    if newbar:
        if s['hour'] and bar['end']-s['hour']>H:s['gaps']+=1
        s['hour']=bar['end'];s['meta']=bar['a']
        event('feed','ALL','scan',bar['a']['regime'],signal=bar)
    for k,b in s['accounts'].items():
        mode='base' if k in ('hour','v21') else k
        ps=b['pos'];intents=b['intent']
        def trigger(c,reason,part=False):
            p=ps[c]
            if 'sell' in p:
                if p['sell']['part'] and not part:
                    p['sell'].update(part=False,t=t,why=reason)
                    event(k,c,'escalate',reason)
                return
            p['sell']=dict(t=t,part=part,why=reason)
            event(k,c,'trigger',reason)
        for c,p in list(ps.items()):
            w=q.get(c)
            if 'sell' in p:
                o=p['sell']; fraction=.5 if o['part'] else 1.
                amount=math.floor(p['qty']*fraction*1e6)/1e6 if o['part'] else p['qty']
                raw=short.sweep(w['bids'],amount) if w and amount else None
                if raw and c in fresh and w['ts']>=o['t']+100 and raw*amount>=5:
                    price=raw*(1-SLIP)
                    share=amount/p['qty']
                    proceeds=price*amount*(1-FEE)
                    pnl=proceeds-p['basis']*share
                    event(k,c,'trim' if o['part'] else 'exit',o['why'],qty=amount,price=price,net=pnl,
                        quote=w['ts'],decision=o['t'],recovered=bool(o.get('blocked')))
                    b['cost']+=raw*amount-proceeds;b['realized']+=pnl
                    if o['part']:
                        p['qty']=float(Decimal(str(p['qty']))-Decimal(str(amount)))
                        p['basis']*=1-share;del p['sell']
                    else:
                        del ps[c];b['closed']+=1;b['last_exit'][c]=t
                        if k=='v21':sold.append(c)
                        continue
                if 'sell' in p and (not raw or t-o['t']>2000 or raw*amount<5) and not o.get('blocked'):
                    o['blocked']=True;b['blocked']+=1;event(k,c,'blocked','no_bid')
            if k!='hour' and c in fresh:
                bid=w['bids'][0][0];p['peak']=max(p['peak'],bid)
                why=exit_reason(p['entry'],p['peak'],bid)
                hist=p['recent']=[z for z in p['recent'] if z[0]>=w['ts']-60000]+[[w['ts'],bid]]
                # Monotone queue for the highest fresh bid over the last minute.
                if len(hist)>1:p['recent']=[x for x in hist[:-1] if x[1]>bid]+[hist[-1]]
                if not why and bid<=hist[0][1]*.985:why='shock'
                if why:trigger(c,why)
            if newbar and p['t']<bar['end']:
                close=bar['closes'][c]
                if k=='hour':p['peak']=max(p['peak'],close)
                why=exit_reason(p['entry'],p['peak'],close,bar['a'][c]['weak']) if k=='hour' else ('weak' if bar['a'][c]['weak'] else '')
                if why:trigger(c,why)
        mark(b,q)
        if not ps:b.update(top=0.,episode=b['realized'],reduced=False)
        elif k!='hour' and not b['stale']:
            episode=b['net']-b['episode']
            b['top']=max(b['top'],episode)
            if episode<=-20 or (b['top']>=20 and episode<=b['top']/2):
                for c in ps:trigger(c,'basket_stop')
            elif b['top']>=20 and not b['reduced'] and episode<=b['top']*2/3:
                for c in ps:trigger(c,'basket_trim',True)
                b['reduced']=True
        for c,p in ps.items():
            order=p.get('sell')
            if not order or order.get('blocked') or order['t']!=t:continue
            n=math.floor(p['qty']*500000)/1e6 if order['part'] else p['qty']
            px=short.sweep(q[c]['bids'],n) if n and c in q else None
            if not px or px*n<5:
                order['blocked']=True;b['blocked']+=1;event(k,c,'blocked','no_bid')
        halted=b['lock'] or b['stale'] or any('sell' in p for p in ps.values())
        for c,o in list(intents.items()):
            if halted or t-o['t']>10000 or o['t']//H!=t//H:
                del intents[c];b['skipped']+=1;event(k,c,'reject','risk_or_timeout');continue
            if c not in fresh or q[c]['ts']<o['t']+100:continue
            cap=min(o['cap'],2000+b['realized']-sum(p['basis'] for p in ps.values()))
            fill=buy(q[c],cap) if cap>=5 else None
            del intents[c]
            if not fill:
                b['skipped']+=1;event(k,c,'reject','insufficient_depth');continue
            ps[c]=dict(**fill,t=t,recent=[])
            b['cost']+=fill['opening']
            event(k,c,'entry','breakout',quote=q[c]['ts'],decision=o['t'],qty=fill['qty'],price=fill['entry'],cost=fill['opening'])
        mark(b,q)
        if newbar:
            for c in PAIR:
                a=bar['a'];cap=2000*target(mode,a,c)
                if not a[c]['enter'] or c in ps or c in intents:continue
                if (halted or b['lock'] or t-bar['end']>120000 or b['last_exit'].get(c,0)>=bar['end']
                    or c not in q0 or not cap):
                    event(k,c,'skip','market' if not cap else 'not_ready');b['skipped']+=1
                else:
                    intents[c]=dict(t=t,cap=cap)
                    event(k,c,'intent','breakout',cap=cap)
    sh=s['short']
    # A later re-entry on the spot reference cancels a still unfilled reversal.
    for c in s['accounts']['v21']['pos']:
        for m in ('watch','entry'):sh.get(m,{}).pop(c,None)
    for ev in short.step(sh,t,q0,swap,sold):
        events.append(dict(ev,version='v22'))
    for e in events:
        if e['event'] in ('entry','exit','blocked','trim','invalid','skip','trigger','reject','watch'):
            s['last']=([ [t,e['version'],e['symbol'],e['event'],e['reason'],e.get('net')] ] + s['last'])[:8]
    return events

def public(s):
    rows={}
    for k,b in s['accounts'].items():
        rows[k]=[b['net'],b['realized'],b['floating'],b['closed'],len(b['pos']),sum('sell' in p for p in b['pos'].values()),b['blocked'],b['dd'],b['cost'],b['stale'],int(b['lock']),b['used'],b['skipped']]
    a=short.summary(s['short'])
    rows['v22']=[a[k] for k in ('net','realized','floating','closed','held','pending','blocked','dd','cost','stale')]+[int(a['invalid'] or s['short'].get('lock',False)),sum(p['locked'] for p in s['short'].get('pos',{}).values()),0]
    m=s['meta']
    return dict(schema=24,at=s['t'],since=s['started'],bar=s['hour'],books=s['ready'],swaps=s['paired'],
        scans=s['scans'],gaps=s['gaps'],regime=m.get('regime','wait'),up=m.get('breadth',0),
        watch=a['watching'],reason=a['reason'],accounts=rows,events=s['last'],
        scale=[round(m[c]['scale'],4) for c in PAIR] if m else [])
