import datetime
import json
import sqlite3
import threading
from pathlib import Path

HERE = Path(__file__).parent
_lock = threading.Lock()


def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=7))).isoformat(timespec='seconds')


def connect(path=HERE / 'data' / 'hydra.db'):
    path = Path(path)
    if str(path) != ':memory:':
        path.parent.mkdir(exist_ok=True)
    # Koneksi dipakai bersama banyak thread; statement dari cache bisa direbut dua thread sekaligus (InterfaceError).
    con = sqlite3.connect(path, check_same_thread=False, timeout=30, cached_statements=0)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    con.executescript((HERE / 'schema.sql').read_text(encoding='utf-8'))
    return con


def upsert_host(con, host, reg, **cols):
    cols = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v) for k, v in cols.items()}
    keys = ['host', 'reg', *cols]
    upd = ', '.join(f'{k}=COALESCE(excluded.{k}, {k})' for k in ['reg', *cols])
    with _lock, con:
        con.execute(f'INSERT INTO hosts ({", ".join(keys)}) VALUES ({", ".join("?" * len(keys))}) '
                    f'ON CONFLICT(host) DO UPDATE SET {upd}', [host, reg, *cols.values()])


def add_features(con, host, feats):
    with _lock, con:
        con.executemany('INSERT OR IGNORE INTO features (host, kind, value) VALUES (?, ?, ?)',
                        [(host, k, v) for k, v in feats])


def features_of(con, host):
    out = {}
    for r in con.execute('SELECT kind, value FROM features WHERE host=?', (host,)):
        out.setdefault(r['kind'], set()).add(r['value'])
    return out


def hosts_sharing(con, host, kinds):
    """Host lain (dari run mana pun / kolam) yang punya nilai fitur sama."""
    q = (f'SELECT DISTINCT f2.host, f2.kind, f2.value FROM features f1 JOIN features f2 '
         f'ON f1.kind=f2.kind AND f1.value=f2.value AND f2.host<>f1.host '
         f'WHERE f1.host=? AND f1.kind IN ({",".join("?" * len(kinds))})')
    return [tuple(r) for r in con.execute(q, (host, *kinds))]


def value_count(con, kind, value):
    return con.execute('SELECT COUNT(DISTINCT host) FROM features WHERE kind=? AND value=?', (kind, value)).fetchone()[0]


def update_run(con, rid, **cols):
    with _lock, con:
        con.execute(f'UPDATE runs SET {", ".join(f"{k}=?" for k in cols)} WHERE id=?', [*cols.values(), rid])


def new_run(con, seed):
    with _lock, con:
        return con.execute('INSERT INTO runs (seed, started, stage) VALUES (?, ?, ?)', (seed, now(), 'Antre')).lastrowid


def new_public_run(con, seed, owner):
    started = now()
    with _lock, con:
        quota = con.execute('''INSERT INTO public_budget(day, used) VALUES (?, 1)
                               ON CONFLICT(day) DO UPDATE SET used = used + 1 WHERE used < 5''', (started[:10],))
        if not quota.rowcount:
            return None
        rid = con.execute("INSERT INTO runs (seed, started, stage) VALUES (?, ?, 'Antre')",
                          (seed, started)).lastrowid
        con.execute('INSERT INTO public_runs (run, owner) VALUES (?, ?)', (rid, owner))
        return rid


def delete_run(con, rid):
    with _lock, con:
        for q in ('DELETE FROM edges WHERE run=?', 'DELETE FROM ledger WHERE run=?', 'DELETE FROM runs WHERE id=?'):
            con.execute(q, (rid,))


def add_edges(con, run, rows):
    with _lock, con:
        con.executemany('INSERT OR IGNORE INTO edges (run, a, b, via) VALUES (?, ?, ?, ?)', [(run, *r) for r in rows])


def log(con, run, kind, detail):
    with _lock, con:
        con.execute('INSERT INTO ledger (at, run, kind, detail) VALUES (?, ?, ?, ?)',
                    (now(), run, kind, json.dumps(detail, ensure_ascii=False) if not isinstance(detail, str) else detail))
