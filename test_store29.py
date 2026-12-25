import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

if __package__:
    from .store29 import Ledger
else:
    from store29 import Ledger


def init(t):
    return dict(revision='29.S1', t=t, since=t, restarts=0)


def resume(s, t):
    s['restarts'] += 1
    s['t'] = t


class Store(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / 'paper29.sqlite'

    def open(self, t=59000):
        return Ledger(self.p, t, init, resume)

    def test_sampling_and_forced_close(self):
        l = self.open()
        l.s['t'] += 1999
        self.assertFalse(l.save([], {}))
        l.s['t'] += 1
        self.assertTrue(l.save([], {}))
        l.s['t'] += 1
        self.assertTrue(l.save([], {}, force=True))
        l.s['t'] += 1
        l.close()
        with sqlite3.connect(self.p) as db:
            self.assertEqual(db.execute('select m from minute order by m').fetchall(), [(0,), (1,)])
            self.assertEqual(json.loads(db.execute('select body from state').fetchone()[0])['t'],61002)
        db.close()
        l = self.open(70000)
        self.assertEqual((l.s['restarts'],l.s['since']), (1,59000))
        l.close()

    def test_event_and_duplicate(self):
        l = self.open()
        l.s['t'] += 1
        self.assertTrue(l.save(['order'], {'bid':1}))
        l.s['bogus'] = 1
        with self.assertRaises(ValueError):
            l.save(['fill'], {})
        with self.assertRaises(RuntimeError):
            l.save([], {}, True)
        self.assertEqual(json.loads(l.db.execute('select payload from tape').fetchone()[0]),
                         [['order'], {'bid':1}])
        l.close()
        l = self.open(60000)
        self.assertNotIn('bogus', l.s)
        l.close()

    def test_rollback_on_late_failure(self):
        a = self.open()
        b = self.open(59500)
        a.s['t'] = 61000
        with self.assertRaises(ValueError):
            a.save(['stale'], {})
        a.close()
        for table in ['tape','minute']:
            self.assertEqual(b.db.execute('select count(*) from '+table).fetchone()[0], int(table=='minute'))
        b.close()

    def test_clock_backwards(self):
        l = self.open()
        l.s['t'] -= 1
        with self.assertRaises(ValueError):
            l.save([], {})
        l.close()
        with self.assertRaises(ValueError):
            self.open(58000)

    def test_dirty_history(self):
        l = self.open()
        with l.db:
            l.db.execute('insert into tape values(61000,"[]")')
        l.close()
        with self.assertRaises(ValueError):
            self.open(62000)

    def test_corrupt_snapshot(self):
        l = self.open()
        with l.db:
            l.db.execute("update state set body='{}'")
        l.close()
        with self.assertRaises(ValueError):
            self.open()

    def test_invalid_number_and_foreign_file(self):
        l = self.open()
        l.s['extra'] = float('nan')
        with self.assertRaises(ValueError):
            l.save([], {}, True)
        l.close()
        self.p.unlink()
        self.p.touch()
        with self.assertRaises(ValueError):
            self.open()


if __name__ == '__main__':
    unittest.main()
