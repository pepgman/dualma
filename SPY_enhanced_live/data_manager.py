# =============================================================================
# SPY Enhanced Live — modules/data_manager.py
# Massive: descarga diaria barras 1min → DuckDB
# IBKR: snapshots real-time → barras 1min en memoria
# =============================================================================

import time
import logging
from datetime import datetime, timedelta, date
from typing import Optional, List, Dict

import duckdb
import pandas as pd
import numpy as np

from config import (DUCKDB_PATH, MASSIVE_API_KEY, MASSIVE_PAUSE_SECONDS,
                    MASSIVE_MAX_RESULTS, STRATEGY)
import db as sqlitedb

logger = logging.getLogger(__name__)


# ─── MASSIVE: DESCARGA DIARIA ────────────────────────────────────────────────

def download_day_from_massive(ticker: str, date_str: str) -> Optional[pd.DataFrame]:
    """
    Descarga barras de 1min de un ticker para un día desde Massive.
    Patrón idéntico a update_db.py download_chunk().
    Returns DataFrame or None.
    """
    from massive import RESTClient
    client = RESTClient(api_key=MASSIVE_API_KEY)

    try:
        aggs = []
        for a in client.list_aggs(
            ticker=ticker, multiplier=1, timespan="minute",
            from_=date_str, to=date_str,
            limit=MASSIVE_MAX_RESULTS,
        ):
            aggs.append({
                "ticker": ticker,
                "ts": pd.Timestamp(a.timestamp, unit="ms", tz="UTC"),
                "open": a.open,
                "high": a.high,
                "low": a.low,
                "close": a.close,
                "volume": a.volume or 0,
                "vwap": getattr(a, "vwap", None),
                "num_trades": getattr(a, "transactions", None),
            })
        if not aggs:
            return None
        df = pd.DataFrame(aggs)
        df["ts"] = df["ts"].dt.tz_localize(None)
        return df
    except Exception as e:
        logger.error(f"Massive error {ticker} {date_str}: {e}")
        return None


def insert_1min_to_duckdb(con, df: pd.DataFrame) -> int:
    """Insert 1min bars into DuckDB. Idéntico a update_db.py."""
    if df is None or df.empty:
        return 0
    con.register("tmp_insert", df)
    con.execute("""
        INSERT OR IGNORE INTO prices_1min
        (ticker, ts, open, high, low, close, volume, vwap, num_trades)
        SELECT ticker, ts, open, high, low, close, volume, vwap, num_trades
        FROM tmp_insert
    """)
    con.unregister("tmp_insert")
    return len(df)


def regenerate_daily(con, ticker: str, start_date: str):
    """Regenerar prices_daily desde 1min. Idéntico a update_db.py."""
    con.execute("""
        INSERT OR REPLACE INTO prices_daily
        (ticker, date, open, high, low, close, volume, vwap)
        SELECT
            ticker,
            CAST(ts AT TIME ZONE 'America/New_York' AS DATE) as date,
            FIRST(open ORDER BY ts) as open,
            MAX(high) as high,
            MIN(low) as low,
            LAST(close ORDER BY ts) as close,
            SUM(volume) as volume,
            CASE WHEN SUM(volume) > 0
                THEN SUM(vwap * volume) / SUM(volume) ELSE NULL
            END as vwap
        FROM prices_1min
        WHERE ticker = ?
            AND CAST(ts AS DATE) >= ?
            AND EXTRACT(HOUR FROM ts AT TIME ZONE 'America/New_York') * 60
                + EXTRACT(MINUTE FROM ts AT TIME ZONE 'America/New_York') >= 570
            AND EXTRACT(HOUR FROM ts AT TIME ZONE 'America/New_York') * 60
                + EXTRACT(MINUTE FROM ts AT TIME ZONE 'America/New_York') < 960
        GROUP BY ticker, CAST(ts AT TIME ZONE 'America/New_York' AS DATE)
        HAVING SUM(volume) > 0
    """, [ticker, start_date])


def update_duckdb_today():
    """
    Descarga barras 1min del último día de trading faltante para todos los tickers
    del universo. Se ejecuta a las 07:00 ET.
    """
    if not MASSIVE_API_KEY:
        logger.error("MASSIVE_API_KEY no configurada")
        return False

    con = duckdb.connect(DUCKDB_PATH)

    # Detectar última fecha en la BD
    last_date = con.execute(
        "SELECT MAX(CAST(ts AS DATE)) FROM prices_1min"
    ).fetchone()[0]

    if last_date is None:
        logger.error("BD vacía — usar script de descarga inicial")
        con.close()
        return False

    # Descargar desde el día siguiente hasta ayer
    import pytz
    et = pytz.timezone("US/Eastern")
    yesterday = (datetime.now(et) - timedelta(days=1)).date()

    start_date = last_date + timedelta(days=1)
    if start_date > yesterday:
        logger.info(f"BD ya actualizada hasta {last_date}")
        con.close()
        return True

    # Obtener tickers del universo
    tickers = [r[0] for r in con.execute(
        "SELECT ticker FROM universe WHERE in_top50 = true"
    ).fetchall()]

    logger.info(f"Actualizando DuckDB: {start_date} → {yesterday}, {len(tickers)} tickers")
    sqlitedb.log_event("INFO", "DuckDB update iniciado",
                       f"{start_date} → {yesterday}, {len(tickers)} tickers")

    total_rows = 0
    current = start_date
    while current <= yesterday:
        date_str = current.isoformat()
        for ticker in tickers:
            df = download_day_from_massive(ticker, date_str)
            if df is not None and not df.empty:
                rows = insert_1min_to_duckdb(con, df)
                regenerate_daily(con, ticker, date_str)
                total_rows += rows
            time.sleep(MASSIVE_PAUSE_SECONDS)
        logger.info(f"  {date_str}: descargado")
        current += timedelta(days=1)

    con.close()
    logger.info(f"DuckDB actualizado: {total_rows} barras nuevas")
    sqlitedb.log_event("INFO", "DuckDB update completado", f"{total_rows} barras")
    return True


# ─── IBKR: BARRAS EN TIEMPO REAL EN MEMORIA ──────────────────────────────────

class LiveBarAggregator:
    """
    Agrega snapshots de precio IBKR en barras de 1min en memoria.
    Mantiene las últimas N barras (slow_period + extra) para calcular indicadores.
    """

    def __init__(self, ticker: str, max_bars: int = 250):
        self.ticker = ticker
        self.max_bars = max_bars
        self.bars: List[Dict] = []       # Barras cerradas de 1min
        self._current_bar = None         # Barra en construcción
        self._current_minute = None

    def add_tick(self, price: float, volume: float = 0, timestamp: datetime = None):
        """
        Agregar un tick (snapshot). Si cambió el minuto, cerrar barra anterior.
        """
        if timestamp is None:
            import pytz
            timestamp = datetime.now(pytz.timezone("US/Eastern"))

        minute = timestamp.replace(second=0, microsecond=0)

        if self._current_minute is None or minute > self._current_minute:
            # Nuevo minuto → cerrar barra anterior si existe
            if self._current_bar is not None:
                self.bars.append(self._current_bar)
                if len(self.bars) > self.max_bars:
                    self.bars = self.bars[-self.max_bars:]

            # Iniciar nueva barra
            self._current_minute = minute
            self._current_bar = {
                'ts': minute,
                'open': price,
                'high': price,
                'low': price,
                'close': price,
                'volume': volume,
            }
        else:
            # Mismo minuto → actualizar barra
            if self._current_bar is not None:
                self._current_bar['high'] = max(self._current_bar['high'], price)
                self._current_bar['low'] = min(self._current_bar['low'], price)
                self._current_bar['close'] = price
                self._current_bar['volume'] += volume

    def get_dataframe(self) -> pd.DataFrame:
        """Retorna todas las barras cerradas como DataFrame."""
        if not self.bars:
            return pd.DataFrame(columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
        return pd.DataFrame(self.bars)

    def get_current_price(self) -> Optional[float]:
        """Último precio conocido."""
        if self._current_bar:
            return self._current_bar['close']
        if self.bars:
            return self.bars[-1]['close']
        return None

    @property
    def bar_count(self) -> int:
        return len(self.bars)


def load_historical_bars(ticker: str, num_bars: int = 250) -> List[Dict]:
    """
    Carga las últimas N barras de 1min de DuckDB para un ticker.
    Se usa al inicio del día para precargar el buffer del LiveBarAggregator.
    """
    con = duckdb.connect(DUCKDB_PATH, read_only=True)
    df = con.execute("""
        SELECT ts, open, high, low, close, volume
        FROM prices_1min
        WHERE ticker = ?
          AND time_min_et >= 570
          AND time_min_et < 960
        ORDER BY ts DESC
        LIMIT ?
    """, [ticker, num_bars]).fetchdf()
    con.close()

    if df.empty:
        return []

    df = df.sort_values('ts').reset_index(drop=True)
    return df.to_dict('records')
