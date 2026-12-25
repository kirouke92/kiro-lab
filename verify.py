"""Offline public release checks. Does not extract archives or open network connections."""
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_files():
    for line in (ROOT / 'SHA256SUMS').read_text().splitlines():
        expected, name = line.split('  ', 1)
        require(Path(name).name == name, 'invalid name')
        require(digest((ROOT / name).read_bytes()) == expected, name)
    archives = defaultdict(dict)
    with (ROOT / 'inventory.csv').open(encoding='utf-8', newline='') as source:
        for row in csv.DictReader(source):
            name, path = row['archive'], row['path']
            require(name in ('research-v1.zip','research-v2.zip','solana-paper.zip'), name)
            require(path not in archives[name], 'duplicate entry')
            archives[name][path] = (int(row['bytes']), row['sha256'])
    for name, entries in archives.items():
        with ZipFile(ROOT / name) as archive:
            require(sorted(archive.namelist()) == sorted(entries), name)
            for path, expected in entries.items():
                data = archive.read(path)
                require((len(data), digest(data)) == expected, path)
    print('Verified archive members:', sum(map(len, archives.values())))


def verify_trades():
    report = json.loads((ROOT / 'replay.json').read_text())
    groups = defaultdict(list)
    with (ROOT / 'trades.csv').open(newline='') as source:
        for row in csv.DictReader(source):
            parts = [float(row[k]) for k in ('gross', 'fee', 'slippage', 'carry')]
            net = float(row['net'])
            require(math.isclose(parts[0] - math.fsum(parts[1:]), net, abs_tol=1e-10), 'costs')
            groups[row['scenario'], row['mode']].append([
                int(row['direction']), row['asset'], int(row['entered_ms']),
                int(row['closed_ms']), row['reason'], parts, net])
    require(len(groups) == 12, 'missing scenario')
    for (scenario, mode), trades in groups.items():
        expected = report[scenario][mode]
        require(len(trades) == expected['closed'], scenario)
        require(digest(json.dumps(trades).encode()) == expected['trades_sha256'], scenario)
        require(math.isclose(math.fsum(r[-1] for r in trades), expected['closed_net'],
                             abs_tol=1e-9), 'net mismatch')
    print('Verified simulation rows:', sum(map(len, groups.values())), 'across', len(groups), 'runs')


if __name__ == '__main__':
    from verify_paper import verify_paper
    verify_files()
    verify_trades()
    verify_paper()
