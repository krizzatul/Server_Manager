"""Istoric persistent, agregat pe minute, cu retenție de 30 zile."""
import sqlite3
import time
from contextlib import closing

from .config import DATA_DIR

DB = DATA_DIR / "metrics.sqlite3"
KEYS = ("cpu", "ram", "rx", "tx", "disk_r", "disk_w")
RETENTION = 30 * 86400


def connect():
    db = sqlite3.connect(DB, timeout=2)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS metrics (t INTEGER PRIMARY KEY, n INTEGER NOT NULL, "
                   + ", ".join(k + " REAL NOT NULL" for k in KEYS) + ")")
        return db
    except Exception:
        db.close()
        raise


def record(t, values):
    bucket = int(t) // 60 * 60
    with closing(connect()) as db, db:
        db.execute("INSERT INTO metrics VALUES (?, 1, ?, ?, ?, ?, ?, ?) "
                   "ON CONFLICT(t) DO UPDATE SET n=n+1, "
                   + ", ".join(k + "=" + k + "+excluded." + k for k in KEYS),
                   (bucket, *values))
        db.execute("DELETE FROM metrics WHERE t < ?", (bucket - RETENTION,))


def history(hours):
    if hours not in (1, 24, 168, 720):
        raise ValueError("Perioadă invalidă")
    step = {1: 60, 24: 300, 168: 1800, 720: 7200}[hours]
    end = int(time.time()) // step * step
    start = end - hours * 3600 + step
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT (t / ?) * ?, " + ", ".join("SUM(" + k + ")/SUM(n)" for k in KEYS)
            + " FROM metrics WHERE t >= ? AND t <= ? GROUP BY 1 ORDER BY 1",
            (step, step, start, int(time.time()))).fetchall()
    result = {"t": [], **{k: [] for k in KEYS}}
    for row in rows:
        result["t"].append(row[0])
        for k, v in zip(KEYS, row[1:]):
            result[k].append(round(v, 1))
    return result
