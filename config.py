"""
================================================================================
CONFIG.PY — Configuración central de la estrategia
================================================================================
Este es el ÚNICO archivo que necesitas editar antes de ejecutar.
Cambia DB_PATH a la ruta de tu archivo .duckdb.
El resto de parámetros se pueden ajustar desde el dashboard.
================================================================================
"""

# ==============================================================================
# RUTA A LA BASE DE DATOS — CAMBIA ESTO
# ==============================================================================
DB_PATH = r"C:\OBR\data\market_data.duckdb"
# ==============================================================================


# ==============================================================================
# PARÁMETROS DE LA ESTRATEGIA (valores por defecto)
# Todos estos se pueden modificar desde el dashboard.
# ==============================================================================

STRATEGY_DEFAULTS = {
    # Medias móviles (en barras de 1 min)
    "fast_period": 60,          # SMA rápida: ~1 hora de mercado
    "slow_period": 195,         # SMA lenta: ~3.25 horas de mercado

    # Filtros de confirmación
    "vol_period": 20,           # Periodo para media de volumen
    "vol_multiplier": 1.2,      # Volumen debe ser > media × este factor
    "adx_period": 14,           # Periodo ADX
    "adx_threshold": 20,        # ADX mínimo para confirmar tendencia

    # Trailing stop
    "atr_period": 14,           # Periodo ATR
    "atr_multiplier": 2.5,      # Stop distance = ATR × este factor

    # Gestión de riesgo
    "risk_per_trade": 0.01,     # 1% del capital por operación
    "max_positions": 5,         # Máximo posiciones simultáneas
    "initial_capital": 10000,   # Capital inicial ($)

    # Costes
    "commission_per_share": 0.005,  # $0.005 por acción
    "slippage_pct": 0.0005,         # 0.05% de slippage
}


# ==============================================================================
# SCORING DE SELECCIÓN DE TICKER
# Pesos para el score compuesto diario
# ==============================================================================

TICKER_SCORE_WEIGHTS = {
    "adx": 0.4,                 # Fuerza de tendencia
    "volume_relative": 0.3,     # Volumen relativo vs media
    "momentum": 0.3,            # Separación entre SMAs
}


# ==============================================================================
# HORARIO DE MERCADO
# ==============================================================================

MARKET_OPEN = "09:30:00"
MARKET_CLOSE = "16:00:00"


# ==============================================================================
# PERIODOS PREESTABLECIDOS PARA EL DASHBOARD
# Se generan dinámicamente, pero estas son las categorías
# ==============================================================================

PRESET_PERIODS = [
    "Últimos 3 meses",
    "Últimos 6 meses",
    # Los semestres H1/H2 de cada año se generan automáticamente
    # a partir del rango de fechas disponible en la BD
]


# ==============================================================================
# RANGOS PARA OPTIMIZACIÓN
# Define los valores que probará el optimizador
# ==============================================================================

OPTIMIZATION_RANGES = {
    "fast_period": {
        "min": 30,
        "max": 120,
        "step": 30,       # era 15 → ahora 4 valores: 30, 60, 90, 120
    },
    "slow_period": {
        "min": 120,
        "max": 390,
        "step": 90,       # era 30 → ahora 4 valores: 120, 210, 300, 390
    },
    "atr_multiplier": {
        "min": 1.5,
        "max": 4.0,
        "step": 1.0,      # era 0.5 → ahora 3 valores: 1.5, 2.5, 3.5
    },
}

# Restricción: fast_period siempre debe ser < slow_period
# El optimizador descarta automáticamente combinaciones inválidas


# ==============================================================================
# TABLAS DE LA BASE DE DATOS
# Nombres exactos según el esquema explorado
# ==============================================================================

DB_TABLES = {
    "prices_1min": "prices_1min",
    "prices_daily": "prices_daily",
    "universe": "universe",
}

DB_COLUMNS = {
    "ticker": "ticker",
    "timestamp": "ts",
    "date": "date",
    "open": "open",
    "high": "high",
    "low": "low",
    "close": "close",
    "volume": "volume",
    "vwap": "vwap",
}
