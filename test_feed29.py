"""Deterministic fixtures using archived v24.Bus / v28.signals28 field names."""
from copy import deepcopy
import unittest

if __package__:
    from .feed29 import H, SYMS, book, hours
else:
    from feed29 import H, SYMS, book, hours

T = 490000 * H


def payload():
    candles = {c: [[T + i*H, 100, 101, 60, 100+i, 200] for i in range(-25, 0)]
               for c in SYMS}
    signals = {c: dict(symbol=c, bar_time=T-H, ready_at=T+100, trend=False,
                       price=99, ema20=98, ema72=99) for c in SYMS}
    return dict(now=T+150, candles=candles, signals=signals)


def sample(swap=False):
    q = dict(ts=T-30, bids=[(100-i, 2.5) for i in range(5)],
             asks=[(100.01+i, 1) for i in range(5)])
    if swap:
        q.update(unit=.01, step=.1, min=.2, verified=T-500, mark=100.,
                 mark_ts=T-10, next_funding=T+H)
    return q


class TestHours(unittest.TestCase):
    def test_aligned(self):
        raw = payload()
        expected = deepcopy(raw)
        end, history = hours(raw, T+200)
        self.assertEqual((end, history), (T, [dict.fromkeys(SYMS, n) for n in range(96, 100)]))
        history[-1]["BTC"] = 200
        self.assertEqual(raw, expected)

    def test_bad_hours(self):
        for key in ("missing", "signal", "time", "volume", "ready", "future", "duplicate"):
            with self.subTest(key=key):
                d = payload()
                if key == "missing":
                    del d["candles"]["ETH"]
                if key == "signal":
                    d["signals"]["XRP"]["price"] = 102
                if key == "time":
                    d["candles"]["BTC"][-25][0] += H
                if key == "volume":
                    d["candles"]["DOT"][-3][5] = 0
                if key == "ready":
                    d["signals"]["BCH"]["ready_at"] = T+151
                if key == "future":
                    d["now"] += 1000
                if key == "duplicate":
                    d["candles"]["SOL"][-2] = d["candles"]["SOL"][-1]
                with self.assertRaises(ValueError):
                    hours(d, T+200)

    def test_stale_or_unusable_payload(self):
        for d, t in ((payload(), T+H), (None, T), (payload(), True), (payload(), T-1)):
            with self.assertRaises(ValueError):
                hours(d, t)


class TestBook(unittest.TestCase):
    def test_spot_is_not_contracts(self):
        q = sample()
        f = book({"BTC": q}, "BTC", 1, T)
        self.assertEqual((f["ts"], f["recv"], f["recv_kind"]), (T-30, T, "observer"))
        self.assertEqual(f["bids"][0], [100, 2.5])
        f["bids"][0][1] = 0
        self.assertEqual(q, sample())
        self.assertEqual(book({"BTC": q}, "BTC", 1, T+1)["ts"], f["ts"])

    def test_contracts_to_base(self):
        q = dict(sample(True), recv=T-15)
        f = book({"ETH": q}, "ETH", -1, T)
        self.assertEqual((f["recv"], f["recv_kind"]), (T-15, "source"))
        self.assertEqual((f["unit"], f["step"], f["min"]), (.01, .1, .2))
        self.assertEqual((f["lot_base"], f["min_base"]), (.001, .002))
        self.assertEqual(f["bids"][0], [100, .025])
        self.assertEqual(f["asks"][0], [100.01, .01])
        self.assertEqual(f["next_funding"], T+H)

    def test_wrong_product(self):
        for c, side, q in (("BTC", 1, sample(True)), ("ETH", -1, sample()),
                           ("SOL", -1, sample(True)), ("BTC", True, sample()),
                           ("BTC", 1, dict(sample(), instId="ETH-USDT"))):
            self.assertIsNone(book({c:q}, c, side, T))

    def test_contract_freshness(self):
        for k, v in (("unit", 0), ("step", float("nan")), ("min", True), ("mark", -1),
                     ("mark_ts", T-2001), ("mark_ts", T+1), ("verified", T-300001),
                     ("verified", T+1), ("next_funding", T), ("next_funding", T+24*H)):
            with self.subTest(key=k, value=v):
                q = sample(True)
                q[k] = v
                self.assertIsNone(book({"BTC": q}, "BTC", -1, T))

    def test_invalid_quotes(self):
        bids = sample()["bids"]
        for patch in (dict(ts=T-2001), dict(ts=T+1), dict(recv=T-31), dict(recv=T+1),
                      dict(bids=bids[:4]), dict(asks=[]), dict(bids=bids[::-1]),
                      dict(asks=bids[::-1]), dict(bids=[bids[1]]+bids[1:]),
                      dict(bids=[(100, float("inf"))]+bids[1:]), dict(bids=None)):
            with self.subTest(patch=patch):
                self.assertIsNone(book({"BTC": dict(sample(), **patch)}, "BTC", 1, T))


if __name__ == "__main__":
    unittest.main()
