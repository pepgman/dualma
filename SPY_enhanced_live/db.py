# =============================================================================
# SPY Enhanced Live — db.py
# SQLite WAL mode. Trades, signals, state, events.
# =============================================================================

import sqlite3
import logging
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

from config import DB_PATH, STRATEGY

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
-- Trades (posiciones intradía)
CREATE TABLE IF NOT EXISTS trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker          TEXT NOT NULL,
    date_entry      TEXT NOT NULL,
    time_entry      TEXT,
    entry_price     REAL NOT NULL,
    shares          INTEGER NOT NULL,
    stop_loss       REAL NOT NULL,
    date_exit       TEXT,
    time_exit       TEXT,
    exit_price      REAL,
    exit_reason     TEXT,          -- trailing_stop | cruce_bajista | fin_de_dia | manual
    pnl_gross       REAL,
    pnl_net         REAL,          -- after commission + slippage
    commission      REAL DEFAULT 0,
    slippage        REAL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'OPEN',
    ibkr_entry_id   INTEGER,
    ibkr_exit_id    INTEGER,
    notes           TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);

-- Señales diarias (score D-1 + ticker seleccionado)
CREATE TABLE IF NOT EXISTS signals (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    date            TEXT NOT NULL,
    best_ticker     TEXT,
    best_score      REAL,
    scores_json     TEXT,          -- JSON [{ticker, adx, vol_relative, momentum, score}, ...]
    details         TEXT,
    created_at      TEXT DEFAULT (datetime('now')),
    UNIQUE(date)
);

-- Estado del sistema (clave-valor)
CREATE TABLE IF NOT EXISTS system_state (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    updated_at      TEXT DEFAULT (datetime('now'))
);

-- Log de eventos
CREATE TABLE IF NOT EXISTS event_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    level           TEXT NOT NULL,
    event           TEXT NOT NULL,
    details         TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);

-- Índices
CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status);
CREATE INDEX IF NOT EXISTS idx_trades_date   ON trades(date_entry);
CREATE INDEX IF NOT EXISTS idx_signals_date  ON signals(date);
"""


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"DB error: {e}")
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript(SCHEMA_SQL)
    if get_virtual_capital() is None:
        set_state("virtual_capital", str(STRATEGY["initial_capital"]))
    logger.info(f"Base de datos inicializada: {DB_PATH}")


# ─── SYSTEM STATE ─────────────────────────────────────────────────────────────

def set_state(key: str, value: str):
    with get_db() as conn:
        conn.execute("""
            INSERT INTO system_state(key, value, updated_at)
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
        """, (key, value))


def get_state(key: str, default: str = None) -> Optional[str]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT value FROM system_state WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default


# ─── CAPITAL VIRTUAL ──────────────────────────────────────────────────────────

def get_virtual_capital() -> Optional[float]:
    val = get_state("virtual_capital")
    return float(val) if val else None


def update_virtual_capital(pnl_net: float):
    current = get_virtual_capital()
    new_capital = current + pnl_net
    set_state("virtual_capital", str(round(new_capital, 2)))
    logger.info(f"Capital: ${current:.2f} + ${pnl_net:.2f} = ${new_capital:.2f}")


# ─── TRADES ───────────────────────────────────────────────────────────────────

def open_trade(data: Dict[str, Any]) -> int:
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO trades (ticker, date_entry, time_entry, entry_price,
                                shares, stop_loss, ibkr_entry_id, notes, status)
            VALUES (:ticker, :date_entry, :time_entry, :entry_price,
                    :shares, :stop_loss, :ibkr_entry_id, :notes, 'OPEN')
        """, data)
        return cur.lastrowid


def close_trade(trade_id: int, exit_price: float, exit_reason: str,
                exit_time: str = None, commission: float = 0,
                slippage: float = 0, ibkr_exit_id: int = None):
    with get_db() as conn:
        trade = conn.execute(
            "SELECT * FROM trades WHERE id = ?", (trade_id,)
        ).fetchone()
        if not trade:
            raise ValueError(f"Trade {trade_id} no encontrado")

        pnl_gross = (exit_price - trade["entry_price"]) * trade["shares"]
        pnl_net = pnl_gross - commission - slippage

        conn.execute("""
            UPDATE trades
            SET exit_price = ?, exit_reason = ?, pnl_gross = ?, pnl_net = ?,
                commission = ?, slippage = ?, date_exit = date('now'),
                time_exit = ?, ibkr_exit_id = ?,
                status = 'CLOSED', updated_at = datetime('now')
            WHERE id = ?
        """, (exit_price, exit_reason, round(pnl_gross, 2), round(pnl_net, 2),
              round(commission, 4), round(slippage, 4),
              exit_time, ibkr_exit_id, trade_id))

    update_virtual_capital(pnl_net)
    return {"pnl_gross": round(pnl_gross, 2), "pnl_net": round(pnl_net, 2)}


def get_open_trades() -> List[Dict]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM trades WHERE status = 'OPEN' ORDER BY date_entry ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_trade_history(n: int = 100) -> List[Dict]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM trades ORDER BY date_entry DESC LIMIT ?", (n,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_stats() -> Dict[str, Any]:
    with get_db() as conn:
        row = conn.execute("""
            SELECT
                COUNT(*) AS total_trades,
                SUM(CASE WHEN pnl_net > 0 THEN 1 ELSE 0 END) AS wins,
                SUM(CASE WHEN pnl_net <= 0 THEN 1 ELSE 0 END) AS losses,
                SUM(pnl_net) AS total_pnl,
                AVG(pnl_net) AS avg_pnl,
                MAX(pnl_net) AS best_trade,
                MIN(pnl_net) AS worst_trade
            FROM trades WHERE status = 'CLOSED'
        """).fetchone()
        stats = dict(row)
        total = stats["total_trades"] or 0
        wins = stats["wins"] or 0
        stats["win_rate"] = round((wins / total * 100), 1) if total > 0 else 0
        return stats


# ─── SIGNALS ──────────────────────────────────────────────────────────────────

def save_signal(data: Dict[str, Any]) -> int:
    with get_db() as conn:
        cur = conn.execute("""
            INSERT INTO signals (date, best_ticker, best_score, scores_json, details)
            VALUES (:date, :best_ticker, :best_score, :scores_json, :details)
            ON CONFLICT(date) DO UPDATE SET
                best_ticker=excluded.best_ticker, best_score=excluded.best_score,
                scores_json=excluded.scores_json, details=excluded.details
        """, data)
        return cur.lastrowid


def get_signal(date_str: str) -> Optional[Dict]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM signals WHERE date = ?", (date_str,)
        ).fetchone()
        return dict(row) if row else None


def get_recent_signals(n: int = 20) -> List[Dict]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM signals ORDER BY date DESC LIMIT ?", (n,)
        ).fetchall()
        return [dict(r) for r in rows]


# ─── EVENT LOG ────────────────────────────────────────────────────────────────

def log_event(level: str, event: str, details: str = None):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO event_log (level, event, details) VALUES (?, ?, ?)",
            (level, event, details)
        )


def get_recent_events(n: int = 50) -> List[Dict]:
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM event_log ORDER BY created_at DESC LIMIT ?", (n,)
        ).fetchall()
        return [dict(r) for r in rows]
