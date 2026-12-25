"""Frozen spot-only decision policy. Closes, oldest to newest, all 10 symbols aligned."""
import math
SYMS="BTC ETH SOL XRP ADA LINK AVAX LTC DOT BCH".split()
PAIR=("BTC","ETH")
def positive(p):
    return type(p) in (float,int) and math.isfinite(p) and p>0
def analysis(closes):
    if set(closes)!=set(SYMS) or len({len(x) for x in closes.values()})!=1 or any(
        len(row)<49 or not all(positive(x) for x in row[-49:]) for row in closes.values()):
        raise ValueError("incomplete history")
    moves={k:v[-1]/v[-25]-1 for k,v in closes.items()}
    up=sum(v>0 for v in moves.values())
    down=sum(v<0 for v in moves.values())
    leaders=all(moves[k]>0 for k in PAIR)
    regime='up' if leaders and up>=7 else 'down' if all(moves[k]<0 for k in PAIR) and down>=7 else 'mixed'
    out=dict(regime=regime,breadth=up,down=down,leaders=leaders)
    for k in PAIR:
        v=closes[k]
        rms=math.sqrt(math.fsum((v[i]/v[i-1]-1)**2 for i in range(-24,0))/24)
        out[k]=dict(enter=v[-1]>max(v[-25:-1]) and v[-1]>v[-7],
                    weak=v[-1]<math.fsum(v[-12:])/12,scale=max(.25,min(1.,.006/max(.0001,rms))))
    return out
def target(version,a,coin):
    if version not in ('base','v23','v24') or coin not in PAIR:raise ValueError('version or asset')
    if not a[coin]['enter'] or (version=='v24' and a['regime']!='up'):return 0.
    return .1 if version=='base' else .1*a[coin]['scale']
def exit_reason(entry,peak,bid,weak=False):
    if not all(positive(v) for v in [entry,peak,bid]):raise ValueError('price')
    if bid<=entry*.97:return 'stop'
    if peak>=entry*1.02 and bid<=entry+(peak-entry)*.5:return 'trail'
    return 'weak' if weak else ''
