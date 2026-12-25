"""Offline V2.9 hourly sensitivity analysis. No network, order interface or parameter search."""
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__:
    from . import engine29 as model
else:
    import engine29 as model

ROOT = Path(__file__).resolve().parent
BARS = ROOT / 'bars.csv.gz'
REPORT = ROOT / 'replay.json'
MYT = timezone(timedelta(hours=8))
H, CAPITAL, SIZE = 3600000, 2000., 100.
START, END = (int(datetime(y, 12, 1, tzinfo=MYT).timestamp()*1000) for y in (2024, 2026))


def history(path=BARS, start=START, end=END):
    """Reset rolling state on gaps. Abort scoring if even one required hour is absent."""
    rows, window = [], deque(maxlen=4)
    expected = start - 3*H
    with gzip.open(path, 'rt', encoding='utf8') as source:
        for row in csv.DictReader(source):
            t = int(row['ms'])
            if not start - 3*H <= t < end:
                continue
            if row['venue'] != 'Binance' or t != expected:
                window.clear()
                raise ValueError('non-contiguous or mixed series')
            opens, closes = {}, {}
            for coin in model.SYMS:
                o, h, l, c = (float(row[coin+'_'+s]) for s in 'ohlc')
                if not (0 < l <= min(o, c) <= max(o, c) <= h < math.inf and math.isfinite(o+c)):
                    raise ValueError('OHLC')
                opens[coin], closes[coin] = o, c
            expected += H
            window.append(closes)
            if t >= start:
                rows.append((t, opens, closes, model.decide(list(window))))
    if expected != end:
        raise ValueError('truncated series')
    return rows


def mark(pos, px, age, fee, slip, funding):
    side, _, entry, _ = pos
    gross = SIZE * side * (px / entry - 1)
    turnover = SIZE * (1 + px / entry)
    carry = SIZE * funding * math.ceil(age / 8) if side < 0 else 0.
    return gross, fee * turnover, slip * turnover, carry


def balance(components):
    return components[0] - sum(components[1:])


def replay(rows, mode='both', fee=.001, slip=.0005, funding=.0001, delay=1, lock_losses=True):
    """Signal from hour i is available after it closes. Earliest fill is open of i+2."""
    if mode not in ('both', 'long_only', 'cash') or type(delay) is not int or delay < 1:
        raise ValueError('mode/delay')
    equity, peak, cooldown = [CAPITAL], 0., 0
    settled = high = CAPITAL
    pos = pending = lock = halt = None
    trades, why = [], Counter()
    last_closes = {}
    previous = None
    for t, opens, closes, signal in rows:
        if previous is not None and t != previous + H:
            raise ValueError('gap or duplicate')
        previous = t
        if pending and pending[0] == t:
            _, side, sym, reason = pending
            if side:
                pos = side, sym, opens[sym], t
                peak = 0.
            else:
                direction, asset, _, entered = pos
                components = mark(pos, opens[asset], (t-entered)//H, fee, slip, funding)
                trades.append((direction, asset, entered, t, reason, components, balance(components)))
                settled += balance(components)
                cooldown, lock, pos = t+H, direction, None
            pending = None
        high = max(high, settled)
        if lock_losses and halt is None and settled <= max(.97*CAPITAL, .95*high) and not pos:
            halt = t
        side, sym, reason = signal
        now = t + H
        if pos:
            direction, asset, entry, entered = pos
            px, age = closes[asset], (now-entered)//H
            components = mark(pos, px, age, fee, slip, funding)
            peak = max(peak, direction*(px/entry-1))
            if not pending:
                condition = model.exit_reason(direction, entry, peak, age, [last_closes[asset], px])
                if condition:
                    pending = (now + delay*H, 0, asset, condition)
            why['held'] += 1
        else:
            if lock is not None and side != lock:
                lock = None
            if pending:
                why['entry_in_flight'] += 1
            elif halt is not None:
                why['halted_hours'] += 1
            elif not side:
                why['flat_'+reason] += 1
            elif mode == 'cash' or (mode == 'long_only' and side < 0):
                why['disabled'] += 1
            elif now < cooldown or lock == side:
                why['cooldown_or_same_trend'] += 1
            else:
                pending = (now + delay*H, side, sym, reason)
                why['queued'] += 1
        # Liquidation mark includes estimated exit costs. It never creates a closed trade.
        equity.append(settled + (balance(components) if pos else 0.))
        high = max(high, equity[-1])
        if lock_losses and halt is None and equity[-1] <= max(.97*CAPITAL, .95*high):
            halt = now
        last_closes = closes
    return equity, trades, dict(why), pos, pending, halt


def metrics(equity):
    days = equity[::24]
    if len(equity) != 1 + 730*24 or min(equity) <= 0:
        raise ValueError('not a complete two-year account')
    pnl = [b-a for a, b in zip(days, days[1:])]
    months = Counter()
    for i, delta in enumerate(pnl):
        months[datetime.fromtimestamp(START/1000 + 86400*i, MYT).strftime('%Y-%m')] += delta
    net = days[-1] - days[0]
    high, dd = CAPITAL, 0.
    for x in equity:
        high = max(high, x)
        dd = max(dd, 1-x/high)
    return dict(net=net, mean_day_pct=100*sum(x/y for x, y in zip(pnl, days))/len(pnl),
                geom_day_pct=100*((days[-1]/days[0])**(1/730)-1),
                avg_day_usdt=net/730, avg_day_initial_pct=100*net/(730*CAPITAL),
                year_net=[sum(pnl[:365]), sum(pnl[365:])],
                positive_months=sum(x>0 for x in months.values()), month_net=dict(months),
                worst_month=min(months.items(), key=lambda item:item[1]),
                net_minus_best_day=net-max(pnl), hourly_dd_pct=100*dd)


def summarize(rows, **options):
    eq, trades, reasons, pos, pending, halt = replay(rows, **options)
    result = metrics(eq)
    settled = sum(q[-1] for q in trades)
    result.update(lock_start_ms=halt, closed=len(trades), closed_net=settled, open_position=pos, pending=pending,
                  open_estimate=result['net']-settled if pos else None, hours=reasons,
                  exit_reasons=dict(Counter(q[4] for q in trades)),
                  closed_net_minus_best=settled-max((q[-1] for q in trades), default=0.),
                  trades_sha256=hashlib.sha256(json.dumps(trades).encode()).hexdigest())
    for side, name in ((1, 'long'), (-1, 'short')):
        subset = [q for q in trades if q[0] == side]
        totals = [sum(q[-2][i] for q in subset) for i in range(4)]
        result[name] = dict(closed=len(subset), wins=sum(q[-1]>0 for q in subset),
                            losses=sum(q[-1]<0 for q in subset), gross=totals[0],
                            fees=totals[1], slip=totals[2], funding=totals[3], net=balance(totals),
                            positive_gross_nonpositive_net=sum(q[-2][0]>0>=q[-1] for q in subset))
    if not math.isclose(result['long']['net']+result['short']['net'], settled, abs_tol=1e-8):
        raise ValueError('attribution mismatch')
    return result


def study():
    rows = history()
    result = dict(source_sha256=hashlib.sha256(BARS.read_bytes()).hexdigest(),
                  source='Previously seen Binance spot OHLC, approximate shorts; development only',
                  window_MYT='[2024-12-01, 2026-12-01)', hours=len(rows), days=730, months=24,
                  limitations='No books, swap basis, actual funding, partial fills, intrabar risk or latency evidence. Hour-end only. No production P&L.',
                  assumptions='USDT 2000 start, 100 max single entry, 1 hour delay after close for both sides, hourly pending exit marks include liquidation costs. Fee/slip on turnover, short carry on opening notional per started 8h. First decision at end of first scored hour after 3 prior hours of warmup.',
                  signals=dict(Counter(signal[0] for _,_,_,signal in rows)),
                  cash=summarize(rows,mode='cash'))
    # Same initial notional as a single V2.9 entry. Static exposure is not volatility matched.
    equal = ('BTC','ETH')
    result['passive_100_mark'] = metrics([CAPITAL] + [
        CAPITAL + sum(balance(mark((1, coin, rows[0][1][coin], START), c[coin], 1, .001,.0005,0))/2
                      for coin in equal) for t, o, c, s in rows])
    for tag, fee, slip, delay in (('base',10,5,1), ('fee2_slip3',20,15,1),
                                  ('fee2',20,5,1), ('slip3',10,15,1), ('delay2',10,5,2)):
        pair = dict(fee_bps=fee, slip_bps=slip, short_carry_bps=1, delay_hours=delay)
        for mode in ('long_only','both'):
            pair[mode] = summarize(rows, mode=mode, fee=fee/1e4, slip=slip/1e4, delay=delay)
        pair['increment_net'] = pair['both']['net'] - pair['long_only']['net']
        pair['increment_dd_pp'] = pair['both']['hourly_dd_pct'] - pair['long_only']['hourly_dd_pct']
        pair['change_in_closed_longs_net'] = pair['both']['long']['net']-pair['long_only']['long']['net']
        result[tag] = pair
        if tag == 'base' and any(pair[m]['lock_start_ms'] for m in ('both','long_only')):
            result['diagnostic_only_no_loss_lock_ineligible'] = {
                m:summarize(rows, mode=m, lock_losses=False) for m in ('both','long_only')}
    # Stops occur on different dates. Compare both books at the first halt, marks only.
    locks = [result['base'][m]['lock_start_ms'] for m in ('long_only','both')]
    if any(locks):
        cutoff = min(t for t in locks if t is not None)
        matched = {'end_ms_excl': cutoff}
        for m in ('long_only','both'):
            eq, trades, _, pos, pending, _ = replay(rows[:(cutoff-START)//H], mode=m)
            matched[m] = dict(total_mark_net=eq[-1]-CAPITAL, closed=len(trades),
                              closed_net=sum(q[-1] for q in trades),
                              closed_short_net=sum(q[-1] for q in trades if q[0] == -1),
                              open_position=pos, pending=pending)
        matched['increment_mark_net'] = matched['both']['total_mark_net'] - matched['long_only']['total_mark_net']
        result['before_first_lock'] = matched
    return result


if __name__ == '__main__':
    payload = json.dumps(study(), indent=2, sort_keys=True, allow_nan=False)+'\n'
    if sys.argv[1:] == ['--verify']:
        if REPORT.read_text() != payload:
            raise ValueError('replay differs from recorded result')
        print('V2.9 730-day replay matches')
    elif not sys.argv[1:]:
        print(payload, end='')
    else:
        raise SystemExit('python3 -B v29/replay29.py [--verify]')
