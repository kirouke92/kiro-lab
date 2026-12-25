"""Validate the 25 December 2026 paper snapshot independently of the replays."""
import csv
import math
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def rows(name):
    with (ROOT / ('paper-' + name + '.csv')).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def match(actual, expected, context):
    check(math.isclose(actual, float(expected), rel_tol=0, abs_tol=1e-8), context)


def verify_paper():
    books = {(x['family'], x['strategy']): x for x in rows('books')}
    check(len(books) == 18, 'expected 18 strategy rows')
    grouped = defaultdict(list)
    unique = set()
    fast = set()
    counts = defaultdict(int)
    for family in ('main', 'fast', 'shadow'):
        for row in rows(family):
            key = row.get('family', family), row['strategy']
            check(key in books, key)
            start = int(row['entry_ms'])
            end = row.get('exit_ms', row.get('event_ms'))
            event = row.get('event', 'exit' if end else 'open')
            check(event in ('exit', 'open', 'trim'), event)
            check(bool(end) == bool(row['net_usdt']) == (event != 'open'), key)
            if end:
                check(start < int(end), 'bad event order')
            if books[key]['state_ms']:
                check(int(end or start) <= int(books[key]['state_ms']), 'future event')
            position = key, row['asset'], start
            check((position, event) not in unique, 'duplicate event')
            unique.add((position, event))
            if event == 'exit':
                counts[family] += 1
            if family == 'fast':
                match(float(row['fees_usdt']) + float(row['slippage_usdt']), row['cost_usdt'], key)
                if key[1] == 'rules':
                    fast.add((row['asset'], row['entry_ms'], end, row['leg']))
            grouped[key].append((event, row))
    for pos, kind in unique:
        check(((pos, 'exit') in unique) != ((pos, 'open') in unique), pos)
    for key, book in books.items():
        entries = grouped[key]
        check(sum(e == 'exit' for e, r in entries) == int(book['closed']), key)
        if book['open']:
            check(sum(e == 'open' for e, r in entries) == int(book['open']), key)
        if book['wins']:
            check(sum(float(r['net_usdt'] or 0) > 0 for e, r in entries) == int(book['wins']), key)
        if book['floating_usdt']:
            match(math.fsum(float(r['floating_usdt'] or 0) for e, r in entries), book['floating_usdt'], key)
        match(math.fsum(float(r['net_usdt'] or 0) for e, r in entries), book['realized_usdt'], key)
    check(counts == {'main': 48, 'fast': 80, 'shadow': 168}, counts)
    print('Paper closes by family:', dict(counts))
    signals = rows('screen')
    check(len(signals) == len({(r['asset'], r['bar_close_ms']) for r in signals}) == 1330, 'signals')
    groups = defaultdict(list)
    for r in signals:
        groups[r['status'], r['leg'], r['market']].append(int(r['bar_close_ms']))
        if r['status'] == 'closed':
            fast.remove((r['asset'], r['entry_ms'], r['exit_ms'], r['leg']))
    check(not fast, 'unpaired rules trades')
    for r in rows('screen-counts'):
        times = groups.pop((r['status'], r['leg'], r['market']))
        check((len(times), min(times), max(times)) ==
              tuple(int(r[k]) for k in ('count', 'first_ms', 'last_ms')), 'signal bounds')
    check(not groups, 'unlisted screen groups')
    print('Verified screening records:', len(signals))


if __name__ == '__main__':
    verify_paper()
