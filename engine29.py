"""V2.9 S1. Pure signal and close evaluation. No account or exchange access."""
from math import isfinite
SYMS = tuple('BTC ETH SOL XRP ADA LINK AVAX LTC DOT BCH'.split())
H = 3600000
FEE, SLIP, CARRY = .001, .0005, .0001

def positive(x):
    return type(x) in (int, float) and 0 < x < 1e15 and isfinite(x)

def decide(history):
    """Accept exactly four synchronized closed bars, validated by feed29.hours."""
    if (not isinstance(history,(list,tuple)) or len(history)!=4 or
        not all(isinstance(row,dict) and all(positive(row.get(k)) for k in SYMS)
                for row in history)):
        return 0,None,'incomplete'
    moves = {k: history[-1][k]/history[0][k]-1 for k in SYMS}
    legs = [b[k]/a[k]-1 for k in ('BTC','ETH') for a,b in zip(history, history[1:])]
    if any(abs(v)>=.025-1e-12 for v in legs):
        return 0,None,'shock'
    side = 1 if min(legs)>0 else -1 if max(legs)<0 else 0
    if not side:
        return 0,None,'mixed'
    if sum(side*v>0 for v in moves.values())<6:
        return 0,None,'narrow'
    symbol = max(('BTC','ETH'), key=lambda k:side*moves[k])
    if side*moves[symbol] <= 2*(FEE+SLIP)+1e-12:
        return 0,None,'friction'
    return side,symbol,'slow_fall' if side==-1 else 'slow_rise'

def exit_reason(side,entry,peak,age,closes):
    if (side not in (1,-1) or not positive(entry) or
        not (isfinite(peak) and peak>=0 and age>=0) or
        len(closes)<2 or not all(positive(x) for x in closes[-2:])):
        raise ValueError("invalid exit data")
    ret = side*(closes[-1]/entry-1)
    if ret <= -.01+1e-12:
        return 'stop'
    if peak >= .006-1e-12 and ret <= (2*peak/3)+1e-12:
        return 'protect'
    if side*(closes[-1]-closes[-2])<0:
        return 'reversal'
    if age>=6:
        return 'timeout'
    return None
