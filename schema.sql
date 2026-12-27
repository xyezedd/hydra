CREATE TABLE IF NOT EXISTS hosts (
    host TEXT PRIMARY KEY,
    reg TEXT NOT NULL,
    source TEXT,
    status INTEGER,
    ip TEXT,
    title TEXT,
    relevan REAL,
    label TEXT,
    reasons TEXT,
    fetched_at TEXT,
    final_url TEXT,
    text TEXT,         -- teks halaman (dipotong), dataset ML
    label_src TEXT     -- label kebenaran: 'urlscan:judol' (positif) / 'neg:<sumber>' (negatif) / 'manual:<label>'
);
CREATE TABLE IF NOT EXISTS features (
    host TEXT NOT NULL,
    kind TEXT NOT NULL,
    value TEXT NOT NULL,
    UNIQUE (host, kind, value)
);
CREATE INDEX IF NOT EXISTS features_kv ON features (kind, value);
CREATE TABLE IF NOT EXISTS edges (
    run INTEGER NOT NULL,
    a TEXT NOT NULL,
    b TEXT NOT NULL,
    via TEXT NOT NULL,
    UNIQUE (run, a, b, via)
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    seed TEXT NOT NULL,
    started TEXT,
    finished TEXT,
    stage TEXT,
    outdir TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    run INTEGER,
    kind TEXT NOT NULL,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS public_runs (
    run INTEGER PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    owner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS public_budget (
    day TEXT PRIMARY KEY,
    used INTEGER NOT NULL
);
