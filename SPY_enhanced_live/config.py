# =============================================================================
# SPY Enhanced Live — config.py
# Momentum intraday strategy on S&P 500 stocks, capital parked in SPY.
# All params match validated backtest (engine.py + HANDOFF_SPY_ENHANCED.md).
# =============================================================================

import os
from typing import Dict

# ─── MODO DE OPERACIÓN ────────────────────────────────────────────────────────
PAPER_MODE = True
TWS_HOST = "127.0.0.1"
TWS_PORT = 4002
TWS_CLIENT_ID = 45           # 42=autoinver_live, 44=connors_live, 45=spy_enhanced
TWS_ACCOUNT_ID = "DUP444808"

# ─── DATOS ────────────────────────────────────────────────────────────────────
DUCKDB_PATH = "/home/pep/spy_enhanced_live/market_data.duckdb"
MASSIVE_API_KEY = os.environ.get("MASSIVE_API_KEY", "")
MASSIVE_PAUSE_SECONDS = 0.5
MASSIVE_MAX_RESULTS = 50000

# ─── PARÁMETROS DE ESTRATEGIA (backtest validated: 60/195/3%) ─────────────────
# Source: engine.py STRATEGY_DEFAULTS + HANDOFF validated params
STRATEGY = {
    # SMAs en barras de 1min
    "fast_period": 60,           # SMA rápida (~1h mercado)
    "slow_period": 195,          # SMA lenta (~3.25h mercado)

    # Filtros de confirmación
    "vol_period": 20,            # Periodo media volumen
    "vol_multiplier": 1.2,       # Volumen > media × 1.2
    "adx_period": 14,            # Periodo ADX
    "adx_threshold": 20,         # ADX mínimo

    # Trailing stop (ATR en timeframe 15min)
    "atr_period": 14,            # Periodo ATR
    "atr_multiplier": 2.5,       # Stop distance = ATR × 2.5

    # Gestión de riesgo — HANDOFF dice 3%, config.py backtest dice 1%
    # Resultados validados usan 3%
    "risk_per_trade": 0.03,      # 3% del capital por operación
    "max_positions": 5,          # Máximo posiciones simultáneas (backtest default)
    "max_position_pct": 0.30,    # Hard cap: posición ≤ 30% del capital

    # Costes
    "commission_per_share": 0.005,
    "slippage_pct": 0.0005,      # 0.05%

    # Capital
    "initial_capital": 10000,    # €10,000
}

# ─── SCORING DE SELECCIÓN DE TICKER (D-1) ────────────────────────────────────
# Source: engine.py TICKER_SCORE_WEIGHTS + _score_from_rows()
SCORE_WEIGHTS: Dict[str, float] = {
    "adx": 0.4,
    "volume_relative": 0.3,
    "momentum": 0.3,
}

# ─── HORARIO (Eastern Time) ──────────────────────────────────────────────────
DOWNLOAD_TIME_ET = "07:00"       # Descargar barras D-1 de Massive
SCORE_TIME_ET = "09:25"          # Calcular score D-1, seleccionar ticker
MARKET_OPEN_ET = "09:30"         # Inicio monitoreo intradía
CUTOFF_TIME_ET = "14:30"         # No abrir trades después
FORCE_CLOSE_ET = "15:55"         # Cierre forzado todas las posiciones
MARKET_CLOSE_ET = "16:00"        # Cierre mercado

# ─── MONITOREO INTRADÍA ──────────────────────────────────────────────────────
TICK_INTERVAL_SECONDS = 5        # Pedir snapshot IBKR cada 5s
BAR_INTERVAL_SECONDS = 60        # Agregar barra cada 60s

# ─── PERSISTENCIA ─────────────────────────────────────────────────────────────
DB_PATH = "spy_enhanced.db"
LOG_PATH = "spy_enhanced.log"
LOG_LEVEL = "INFO"

# ─── API SERVER ───────────────────────────────────────────────────────────────
API_HOST = "0.0.0.0"
API_PORT = 5005

# ─── RECONEXIÓN TWS ──────────────────────────────────────────────────────────
RECONNECT_DELAY_BASE = 5
RECONNECT_DELAY_MAX = 120
RECONNECT_MAX_RETRIES = 20
