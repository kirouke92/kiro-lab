"""Pure V2.9 input validation. No network, database, order transport or account.

Inputs are the decoded /live.json payload and v24.Bus.read() snapshots, NOT
unverified exchange messages. v24.spec validates a linear, USDT-settled swap
whose contract value is expressed in the underlying coin, with multiplier 1.
"""
from decimal import Decimal

try:  # flat deployment or PYTHONPATH containing v28
    from signals28 import H, SYMS, extract, number
except ModuleNotFoundError as exc:
    if exc.name != "signals28":
        raise
    from v28.signals28 import H, SYMS, extract, number


def hours(d, recv_ms):
    """Validate all 25 rows per symbol before exposing four finalized closes."""
    try:
        if type(recv_ms) is not int or recv_ms < 25 * H:
            raise ValueError
        end = extract(d, recv_ms)["end"]
        history = []
        for i in range(-4, 0):
            closes = {}
            for c in SYMS:
                r = d["candles"][c][i]
                if type(r[0]) is not int or not number(r[5]):
                    raise ValueError  # never use an empty hour to infer breadth
                closes[c] = r[4]
            history.append(closes)
        return end, history
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError):
        raise ValueError("missing, stale or inconsistent finalized hours") from None


def _recent(ts, t, age=2000):
    return type(ts) is int and 0 < ts <= t <= ts + age


def _base(size, unit):
    # Avoid manufacturing depth by rounding to a whole number of contracts.
    return float(Decimal(str(size)) * Decimal(str(unit)))


def _levels(rows, unit, ascending):
    if not isinstance(rows, (list, tuple)) or len(rows) != 5:
        raise ValueError
    out = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            raise ValueError
        price, size = row
        if not number(price) or not number(size):
            raise ValueError
        if out and (price <= out[-1][0] if ascending else price >= out[-1][0]):
            raise ValueError
        qty = _base(size, unit)
        if not number(qty):
            raise ValueError
        out.append([price, qty])
    return out


def book(raw, symbol, side, t):
    """Return a normalized five-level book or None. All output depth is in coins.

    t is the timestamp of the observer's read. Bus.read() records no socket
    receipt stamp, so recv_kind='observer' never claims socket latency. Repeated
    reads are not new quotes. Callers must check exchange ts against previous
    quotes and the decision time, plus lot, min, spread, depth and funding risk.
    """
    if (type(t) is not int or t <= 0 or type(side) is not int or side not in (-1, 1)
            or symbol not in SYMS or (side == -1 and symbol not in ("BTC", "ETH"))):
        return None
    try:
        q = raw[symbol]
        ts, recv = q["ts"], q.get("recv", t)
        if not _recent(ts, t) or type(recv) is not int or not ts <= recv <= t:
            return None
        product = symbol + ("-USDT" if side == 1 else "-USDT-SWAP")
        if q.get("instId", product) != product:
            return None
        result = dict(ts=ts, recv=recv, recv_kind="source" if "recv" in q else "observer")
        unit = 1
        if side == -1:
            unit, step, minimum = q["unit"], q["step"], q["min"]
            due, verified = q["next_funding"], q["verified"]
            if not (all(map(number, (unit, step, minimum, q["mark"])))
                    and _recent(q["mark_ts"], t) and _recent(verified, t, 300000)
                    and type(due) is int and t < due <= verified + 24 * H):
                return None
            result.update(unit=unit, step=step, min=minimum, lot_base=_base(step, unit),
                          min_base=_base(minimum, unit), mark=q["mark"], mark_ts=q["mark_ts"],
                          next_funding=due, verified=verified)
            if not number(result["lot_base"]) or not number(result["min_base"]):
                return None
        elif any(k in q for k in ("unit", "step", "min", "mark", "mark_ts", "verified", "next_funding")):
            return None  # a swap must never silently become a spot book
        bids = _levels(q["bids"], unit, False)
        asks = _levels(q["asks"], unit, True)
        if bids[0][0] >= asks[0][0]:
            return None
        return dict(result, bids=bids, asks=asks)
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError):
        return None
