"""Pure validation of the existing paper engine's finalized ten-market signals."""
from math import isfinite
SYMS=tuple("BTC ETH SOL XRP ADA LINK AVAX LTC DOT BCH".split())
H=3600000

def number(x):
    return type(x) in (float,int) and isfinite(x) and 0<x<1e15

def extract(d,recv_ms):
    end=recv_ms//H*H
    if type(recv_ms)!=int or type(d.get('now'))!=int or not end<=d['now']<=recv_ms:
        raise ValueError('asof')
    rows={}
    for c in SYMS:
        s=d['signals'][c]
        if (s['symbol']!=c or s['bar_time']!=end-H or type(s['ready_at'])!=int or
            not end<=s['ready_at']<=d['now'] or type(s['trend'])!=bool or
            not all(number(s[k]) for k in ('price','ema20','ema72'))):
            raise ValueError('signal time or content')
        a=d['candles'][c][-25:]
        if len(a)!=25:raise ValueError('history')
        for n,r in enumerate(a):
            if (len(r)<6 or r[0]!=end+(n-25)*H or not all(number(v) for v in r[1:5]) or
                not r[3]<=min(r[1],r[4])<=max(r[1],r[4])<=r[2] or
                not (number(r[5]) or r[5]==0)):
                raise ValueError('incomplete hour')
        px=s['price']
        regime=(s['ema20']>s['ema72'] and px/a[0][4]-1<.12 and a[-1][5]>0)
        br=regime and px>max(r[2] for r in a[-21:-1])
        if px!=a[-1][4] or s['trend']!=br:raise ValueError('signal disagrees with data')
        rows[c]=dict(close=px,prev=a[-2][4],ema20=s['ema20'],regime=regime,regular=br,ready=s['ready_at'])
    return dict(end=end,received=recv_ms,rows=rows)
