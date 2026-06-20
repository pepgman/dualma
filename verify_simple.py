"""
VERIFY_SIMPLE.PY — Traza detallada de 1 mes
Imprime cada decisión del algoritmo para verificar manualmente.
Ejecutar: python verify_simple.py
"""

from engine import get_connection, get_date_range
from engine_spy import run_backtest_spy_enhanced

PERIOD_START = "2026-03-01"
PERIOD_END = "2026-03-27"

params = {
    'fast_period': 90,
    'slow_period': 300,
    'atr_multiplier': 2.5,
    'adx_threshold': 20,
    'vol_multiplier': 1.2,
    'risk_per_trade': 0.03,
    'max_positions': 5,
    'initial_capital': 10000,
    'commission_per_share': 0.005,
    'slippage_pct': 0.0005,
    'enable_pullback': False,
    'cutoff_time': '14:30',
    'enable_protection': False,
}

r = run_backtest_spy_enhanced(
    params=params,
    start_date=PERIOD_START,
    end_date=PERIOD_END,
    num_tickers=1,
    spy_fast=50, spy_slow=200,
)

if 'error' in r:
    print(f"ERROR: {r['error']}")
else:
    print(f"Periodo: {PERIOD_START} -> {PERIOD_END}")
    print(f"Capital final: ${r['final_capital']:.2f}")
    print(f"Retorno: {r['total_return_pct']:.2f}%")
    print(f"SPY B&H: {r.get('spy_buyhold_return', 'N/A')}%")
    print(f"Trades: {r['total_trades']}")
    print()

    # Equity diaria
    print("=== EQUITY DIARIA ===")
    for e in r['daily_equity']:
        print(f"  {e['date']}  equity=${e['equity']:.2f}  in_spy={e.get('in_spy', '?')}")

    print()

    # Tickers seleccionados
    print("=== TICKER SELECCIONADO POR DIA ===")
    for t in r.get('daily_tickers', []):
        print(f"  {t['date']}  ticker={t['ticker']}  score={t['score']}")

    print()

    # Trades
    print("=== TRADES ===")
    for t in r.get('trades', []):
        import pandas as pd
        entry_dt = pd.to_datetime(t['entry_time'])
        exit_dt = pd.to_datetime(t['exit_time'])
        overnight = " !! OVERNIGHT" if entry_dt.date() != exit_dt.date() else ""
        print(f"  {t['ticker']}  entrada={t['entry_time']} ${t['entry_price']:.2f}  "
              f"salida={t['exit_time']} ${t['exit_price']:.2f}  "
              f"shares={t['shares']}  pnl=${t['pnl_net']:.2f}  "
              f"motivo={t['exit_reason']}{overnight}")
