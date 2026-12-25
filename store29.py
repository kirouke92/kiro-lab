"""Standalone paper observer store. One atomic commit per recorded decision."""
import hashlib
import json
from pathlib import Path
import sqlite3


def pack(v):
    return json.dumps(v, allow_nan=False, sort_keys=True, separators=(',', ':'))


def digest(body):
    return hashlib.sha256(body.encode('ascii')).hexdigest()


def check(s, since, last):
    if not (isinstance(s, dict) and s.get('revision') == '29.S1'
            and type(s.get('since')) is int and type(s.get('t')) is int
            and 0 <= s['since'] == since <= last <= s['t']):
        raise ValueError('paper29 invalid state or clock')


class Ledger:
    def __init__(self, path, start_ms, init, resume):
        p = Path(path)
        if p.is_symlink() or type(start_ms) is not int or start_ms < 0:
            raise ValueError('paper29 path or timestamp')
        fresh = not p.exists()
        self.db = db = sqlite3.connect(p, timeout=.5)
        self.failed = False
        try:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA synchronous=FULL')
            with db:
                db.execute('BEGIN IMMEDIATE')
                tables = set(db.execute("SELECT type,name FROM sqlite_master"))
                if fresh and not tables:
                    self.s = init(start_ms)
                    check(self.s, start_ms, start_ms)
                    if self.s['t'] != start_ms:
                        raise ValueError('paper29 initialization time')
                    db.execute('CREATE TABLE state(id INTEGER PRIMARY KEY CHECK(id=1),body TEXT NOT NULL,sha TEXT NOT NULL)')
                    db.execute('CREATE TABLE tape(t INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
                    db.execute('CREATE TABLE minute(m INTEGER PRIMARY KEY,body TEXT NOT NULL)')
                    body = pack(self.s)
                    db.execute('INSERT INTO state VALUES(1,?,?)', (body, digest(body)))
                else:
                    if (tables != {('table', k) for k in ('state', 'minute', 'tape')}
                            or db.execute('PRAGMA quick_check').fetchall() != [('ok',)]):
                        raise ValueError('paper29 database format')
                    rows = db.execute('SELECT id,body,sha FROM state LIMIT 2').fetchall()
                    if len(rows) != 1 or rows[0][0] != 1 or digest(rows[0][1]) != rows[0][2]:
                        raise ValueError('paper29 damaged snapshot')
                    s = self.s = json.loads(rows[0][1])
                    check(s, s['since'], s['since'])
                    since, t = s['since'], s['t']
                    first, last = db.execute('SELECT min(t),max(t) FROM tape').fetchone()
                    m = db.execute('SELECT max(m) FROM minute').fetchone()[0]
                    if ((last is not None and (first < since or last > t))
                            or m != t // 60000 or t > start_ms):
                        raise ValueError('paper29 snapshot inconsistent with history')
                    resume(s, start_ms)
                    check(s, since, t)
                    if s['t'] > start_ms:
                        raise ValueError('paper29 future clock')
                    body = pack(s)
                    db.execute('UPDATE state SET body=?,sha=? WHERE id=1', (body, digest(body)))
                self.since, self.last, self.sha = self.s['since'], self.s['t'], digest(body)
                db.execute('INSERT OR IGNORE INTO minute VALUES(?,?)', (self.last // 60000, body))
        except BaseException:
            db.close()
            raise

    def save(self, events, evidence, force=False):
        if self.failed:
            raise RuntimeError('paper29 store halted')
        try:
            check(self.s, self.since, self.last)
            t = self.s['t']
            if not isinstance(events, list) or not isinstance(evidence, dict):
                raise ValueError('paper29 trace')
            if not events and not force and t - self.last < 2000:
                return False
            body = pack(self.s)
            sha = digest(body)
            with self.db as db:
                db.execute('BEGIN IMMEDIATE')
                if events:
                    latest = db.execute('SELECT max(t) FROM tape').fetchone()[0]
                    if latest is not None and t <= latest:
                        raise ValueError('paper29 duplicate or reversed tape')
                    db.execute('INSERT INTO tape VALUES(?,?)', (t, pack([events, evidence])))
                if t // 60000 != self.last // 60000:
                    db.execute('INSERT INTO minute VALUES(?,?)', (t // 60000, body))
                if db.execute('UPDATE state SET body=?,sha=? WHERE id=1 AND sha=?',
                              (body, sha, self.sha)).rowcount != 1:
                    raise ValueError('paper29 snapshot changed')
            self.last, self.sha = t, sha
            return True
        except BaseException:
            self.failed = True
            raise

    def close(self):
        try:
            if not self.failed and self.s['t'] > self.last:
                self.save([], {}, force=True)
        finally:
            self.db.close()
