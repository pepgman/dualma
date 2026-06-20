# =============================================================================
# SPY Enhanced Live — scheduler.py
# Jobs diarios con bucle while-sleep. Zona horaria: US/Eastern.
# =============================================================================

import logging
import time
import datetime
import threading
import json

import pytz

from config import (DOWNLOAD_TIME_ET, SCORE_TIME_ET, MARKET_OPEN_ET,
                    FORCE_CLOSE_ET, PAPER_MODE, STRATEGY, DUCKDB_PATH)
import db
from modules.connection import conn_manager
from modules.strategy import strategy_engine

logger = logging.getLogger(__name__)
ET = pytz.timezone("US/Eastern")


# ─── JOB 1: 07:00 ET — Descargar datos de Massive ───────────────────────────

def job_download_data():
    """Actualizar DuckDB con barras 1min del día anterior."""
    logger.info("=== JOB 07:00 | Descarga datos Massive ===")
    db.log_event("INFO", "Job download iniciado")

    try:
        from modules.data_manager import update_duckdb_today
        success = update_duckdb_today()
        if success:
            logger.info("DuckDB actualizado correctamente")
        else:
            logger.error("Error actualizando DuckDB")
    except Exception as e:
        logger.error(f"Error en job_download_data: {e}")
        db.log_event("ERROR", "Error descarga Massive", str(e))


# ─── JOB 2: 09:25 ET — Calcular score D-1 y seleccionar ticker ──────────────

def job_compute_scores():
    """Calcular scores con datos del día anterior, seleccionar top 1."""
    logger.info("=== JOB 09:25 | Calculando scores D-1 ===")
    db.log_event("INFO", "Job scoring iniciado")

    try:
        import duckdb
        from modules.scoring import compute_scores_from_duckdb

        con = duckdb.connect(DUCKDB_PATH, read_only=True)

        # Obtener trading days
        from datetime import timedelta
        now_et = datetime.datetime.now(ET).date()
        rows = con.execute("""
            SELECT DISTINCT date_et
            FROM prices_1min
            WHERE date_et IS NOT NULL
            ORDER BY date_et
        """).fetchall()
        trading_days = [r[0] for r in rows]
        con.close()

        if not trading_days:
            logger.error("No hay trading days en DuckDB")
            return

        # Encontrar el día más reciente con datos como proxy para "hoy"
        # (los datos de hoy no existen aún, usamos el último día disponible)
        target_date = trading_days[-1]

        df_scores, best_ticker, best_score = compute_scores_from_duckdb(
            target_date, trading_days
        )

        if best_ticker is None:
            logger.error("No se pudo calcular score para ningún ticker")
            db.log_event("ERROR", "Scoring fallido", "Sin tickers válidos")
            return

        # Guardar en BD
        scores_json = df_scores[['ticker', 'score']].to_json(orient='records') if df_scores is not None else "[]"
        db.save_signal({
            "date": now_et.isoformat(),
            "best_ticker": best_ticker,
            "best_score": best_score,
            "scores_json": scores_json,
            "details": f"D-1={target_date}",
        })

        # Pasar al strategy engine
        strategy_engine.set_daily_ticker(best_ticker, best_score)

        logger.info(f"Ticker del día: {best_ticker} score={best_score}")
        db.log_event("INFO", f"Score: {best_ticker}={best_score}",
                     f"D-1={target_date}")

    except Exception as e:
        logger.error(f"Error en job_compute_scores: {e}", exc_info=True)
        db.log_event("ERROR", "Error scoring", str(e))


# ─── JOB 3: 09:30 ET — Iniciar monitoreo intradía ───────────────────────────

def job_start_intraday():
    """Arranca el loop de monitoreo intradía."""
    logger.info("=== JOB 09:30 | Inicio monitoreo intradía ===")

    if not conn_manager.is_connected:
        logger.error("Sin conexión TWS — no se inicia monitoreo")
        db.log_event("ERROR", "Intraday abortado", "Sin conexión TWS")
        return

    if not strategy_engine.best_ticker:
        logger.warning("Sin ticker seleccionado — no se inicia monitoreo")
        db.log_event("WARNING", "Intraday sin ticker", "Score no calculado")
        return

    strategy_engine.start_intraday()
    db.log_event("INFO", "Intraday iniciado",
                 f"ticker={strategy_engine.best_ticker}")


# ─── JOB 4: 15:55 ET — Cierre forzado ────────────────────────────────────────

def job_force_close():
    """Detener el strategy engine (el propio loop cierra posiciones a 15:55)."""
    logger.info("=== JOB 15:55 | Cierre forzado ===")
    strategy_engine.stop_intraday()
    db.log_event("INFO", "Intraday detenido")


# ─── JOB 5: 16:05 ET — Resumen del día ───────────────────────────────────────

def job_daily_summary():
    """Log de resumen del día."""
    logger.info("=== JOB 16:05 | Resumen del día ===")

    status = strategy_engine.get_status()
    stats = db.get_stats()
    capital = db.get_virtual_capital()

    summary = (f"Capital: ${capital:.2f} | "
               f"Trades totales: {stats['total_trades']} | "
               f"Win rate: {stats['win_rate']}% | "
               f"PnL total: ${stats.get('total_pnl', 0):.2f}")
    logger.info(summary)
    db.log_event("INFO", "Resumen diario", summary)

    # Reset para mañana
    strategy_engine.best_ticker = None
    strategy_engine.best_score = None
    strategy_engine.aggregator = None
    strategy_engine.positions = []
    strategy_engine._last_bar_count = 0
    strategy_engine._last_atr = 0.0


# ─── SCHEDULER (while-sleep) ─────────────────────────────────────────────────

def _parse_time(t: str):
    h, m = t.split(":")
    return int(h), int(m)


JOBS = []

def _build_jobs():
    global JOBS
    dh, dm = _parse_time(DOWNLOAD_TIME_ET)
    sh, sm = _parse_time(SCORE_TIME_ET)
    oh, om = _parse_time(MARKET_OPEN_ET)
    ch, cm = _parse_time(FORCE_CLOSE_ET)

    JOBS = [
        {"id": "download",  "hour": dh, "min": dm, "fn": job_download_data,    "name": "Descarga Massive"},
        {"id": "score",     "hour": sh, "min": sm, "fn": job_compute_scores,   "name": "Score D-1"},
        {"id": "intraday",  "hour": oh, "min": om, "fn": job_start_intraday,   "name": "Inicio intradía"},
        {"id": "close",     "hour": ch, "min": cm, "fn": job_force_close,      "name": "Cierre forzado"},
        {"id": "summary",   "hour": 16, "min": 5,  "fn": job_daily_summary,    "name": "Resumen diario"},
    ]


def run_scheduler_loop():
    """Bucle principal — comprueba cada 15 segundos."""
    _build_jobs()
    last_run = {}

    logger.info(f"Scheduler loop — {len(JOBS)} jobs (US/Eastern)")
    for j in JOBS:
        logger.info(f"  {j['hour']:02d}:{j['min']:02d} ET — {j['name']}")

    while True:
        now_et = datetime.datetime.now(ET)
        today = now_et.date()

        if now_et.weekday() < 5:  # Lunes a viernes
            for job in JOBS:
                if (now_et.hour == job["hour"]
                        and now_et.minute == job["min"]
                        and last_run.get(job["id"]) != today):
                    last_run[job["id"]] = today
                    logger.info(f"[SCHEDULER] {job['name']} ({job['hour']:02d}:{job['min']:02d} ET)")
                    try:
                        job["fn"]()
                    except Exception as e:
                        logger.error(f"[SCHEDULER] Error en {job['name']}: {e}")
                        db.log_event("ERROR", f"Error job {job['id']}", str(e))

        time.sleep(15)


# ─── ARRANQUE ─────────────────────────────────────────────────────────────────

def start_scheduler():
    """Inicializar BD, conectar TWS, arrancar loop."""
    logger.info("=" * 60)
    logger.info(f"SPY Enhanced Live — PAPER_MODE={PAPER_MODE}")
    logger.info("=" * 60)

    db.init_db()

    app = conn_manager.connect()
    if app is None:
        logger.critical("No se pudo conectar a TWS")
        return None

    time.sleep(3)

    sched_thread = threading.Thread(
        target=run_scheduler_loop, name="SchedulerLoop", daemon=True
    )
    sched_thread.start()

    logger.info("Scheduler iniciado")
    db.log_event("INFO", "SPY Enhanced Live iniciado", f"PAPER={PAPER_MODE}")

    return sched_thread
