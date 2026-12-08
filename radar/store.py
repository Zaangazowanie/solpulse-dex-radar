"""SQLite snapshot store — gives the radar its persistence dimension.

Every scan is appended, never rewritten, so a spread's survival across
t0 -> t+1 -> t+2 is measured from real history rather than asserted.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "radar.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  network TEXT NOT NULL,
  pools INTEGER NOT NULL,
  venues INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pools (
  scan_id INTEGER NOT NULL,
  network TEXT NOT NULL,
  dex TEXT NOT NULL,
  pool TEXT NOT NULL,
  pair TEXT NOT NULL,
  price REAL NOT NULL,
  reserve_usd REAL NOT NULL,
  vol24 REAL NOT NULL,
  status TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS spreads (
  scan_id INTEGER NOT NULL,
  ts REAL NOT NULL,
  network TEXT NOT NULL,
  pair TEXT NOT NULL,
  buy_dex TEXT NOT NULL,
  sell_dex TEXT NOT NULL,
  size_usd REAL NOT NULL,
  gross_bp REAL NOT NULL,
  net_bp REAL NOT NULL,
  net_usd REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_spreads_pair ON spreads(network, pair, size_usd, ts);
"""


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=20)
    c.row_factory = sqlite3.Row
    return c


def init() -> None:
    with conn() as c:
        c.executescript(SCHEMA)


KEEP_SCANS = 720          # ~12 hours at a 60s cadence


def prune(keep: int = KEEP_SCANS) -> None:
    """Bound the database. Snapshots are evidence, not an archive: keep the
    recent window that persistence actually needs and drop the rest."""
    with conn() as c:
        cutoff = c.execute("SELECT id FROM scans ORDER BY id DESC LIMIT 1 OFFSET ?", (keep,)).fetchone()
        if not cutoff:
            return
        old = int(cutoff["id"])
        c.execute("DELETE FROM spreads WHERE scan_id <= ?", (old,))
        c.execute("DELETE FROM pools WHERE scan_id <= ?", (old,))
        c.execute("DELETE FROM scans WHERE id <= ?", (old,))


def record_scan(network: str, pools: list[dict], spreads: list[dict]) -> int:
    ts = time.time()
    with conn() as c:
        cur = c.execute(
            "INSERT INTO scans (ts, network, pools, venues) VALUES (?,?,?,?)",
            (ts, network, len(pools), len({p["dex"] for p in pools})),
        )
        scan_id = int(cur.lastrowid)
        c.executemany(
            "INSERT INTO pools (scan_id, network, dex, pool, pair, price, reserve_usd, vol24, status, reason)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(scan_id, network, p["dex"], p["pool"], p["pair"], p["price"],
              p["reserve_usd"], p.get("vol24", 0.0), p.get("status", "ok"), p.get("reason", ""))
             for p in pools],
        )
        c.executemany(
            "INSERT INTO spreads (scan_id, ts, network, pair, buy_dex, sell_dex, size_usd, gross_bp, net_bp, net_usd)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(scan_id, ts, network, s["pair"], s["buy_dex"], s["sell_dex"], s["size_usd"],
              s["gross_bp"], s["net_bp"], s["net_usd"]) for s in spreads],
        )
    if scan_id % 20 == 0:
        prune()
    return scan_id


def history(network: str, pair: str, size_usd: float, limit: int = 12) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT ts, buy_dex, sell_dex, net_bp, net_usd FROM spreads"
            " WHERE network=? AND pair=? AND size_usd=? ORDER BY ts DESC LIMIT ?",
            (network, pair, size_usd, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def scan_count(network: str) -> int:
    with conn() as c:
        row = c.execute("SELECT COUNT(*) AS n FROM scans WHERE network=?", (network,)).fetchone()
    return int(row["n"]) if row else 0


def last_scan(network: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM scans WHERE network=? ORDER BY ts DESC LIMIT 1", (network,)).fetchone()
    return dict(row) if row else None


def venue_summary(network: str, scan_id: int) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT dex, COUNT(*) n, SUM(reserve_usd) reserve, SUM(vol24) vol"
            " FROM pools WHERE scan_id=? AND network=? GROUP BY dex ORDER BY reserve DESC",
            (scan_id, network),
        ).fetchall()
    return [dict(r) for r in rows]


def export_spreads(network: str, limit: int = 500) -> list[dict]:
    with conn() as c:
        rows = c.execute(
            "SELECT * FROM spreads WHERE network=? ORDER BY ts DESC LIMIT ?", (network, limit)
        ).fetchall()
    return [dict(r) for r in rows]
