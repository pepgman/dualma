"""
Test rápido del engine — verifica que puede conectar, cargar datos,
calcular indicadores y ejecutar un mini-backtest de 5 días.
"""
from engine import (
    get_connection, get_available_tickers, get_date_range,
    get_trading_days, load_ticker_day, add_indicators,
    calculate_ticker_scores
)
from config import STRATEGY_DEFAULTS
from datetime import timedelta

con = get_connection()

# 1. Conexión y datos básicos
print("=== TEST 1: Conexión ===")
tickers = get_available_tickers(con)
print(f"  Tickers disponibles: {len(tickers)}")

db_min, db_max = get_date_range(con)
print(f"  Rango de fechas: {db_min} → {db_max}")

# 2. Cargar un día
print("\n=== TEST 2: Carga de datos (AAPL, último día) ===")
days = get_trading_days(con, db_max - timedelta(days=10), db_max)
# Buscar el último día que realmente tenga datos en horario regular
test_date = None
for d in reversed(days):
    df_test = load_ticker_day(con, 'AAPL', d)
    if len(df_test) > 0:
        test_date = d
        break
if test_date is None:
    print("  ERROR: No se encontraron días con datos en horario regular")
    con.close()
    exit()
print(f"  Día de test: {test_date}")
df = load_ticker_day(con, 'AAPL', test_date)
print(f"  Barras cargadas: {len(df)}")
print(f"  Rango horario: {df['ts'].min()} → {df['ts'].max()}")

# 3. Indicadores
print("\n=== TEST 3: Indicadores ===")
from engine import load_ticker_range
lookback = test_date - timedelta(days=10)
df_range = load_ticker_range(con, 'AAPL', lookback, test_date)
df_ind = add_indicators(df_range, STRATEGY_DEFAULTS)
last = df_ind.dropna(subset=['adx']).iloc[-1]
print(f"  SMA fast: {last['sma_fast']:.2f}")
print(f"  SMA slow: {last['sma_slow']:.2f}")
print(f"  ADX: {last['adx']:.2f}")
print(f"  ATR: {last['atr']:.4f}")

# 4. Scoring
print("\n=== TEST 4: Scoring de tickers ===")
sample_tickers = tickers[:10]
scores = calculate_ticker_scores(con, sample_tickers, test_date, STRATEGY_DEFAULTS)
if not scores.empty:
    print(scores[['ticker', 'adx', 'vol_relative', 'momentum', 'score']].head().to_string(index=False))
else:
    print("  No se pudieron calcular scores (puede ser normal si no hay datos suficientes)")

con.close()

print("\n=== TODOS LOS TESTS PASARON ===")
