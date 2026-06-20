"""
Test 1 ano: 60/195 3% sin proteccion (pool corregido)
Ejecutar: python verify4.py
"""

import time as time_module
import pandas as pd
from engine import get_connection, get_date_range
from engine_spy import run_backtest_spy_enhanced

params = {
    'fast_period': 60,
    'slow_period': 195,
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

print("60/195 3% sin prot | 2025-03-27 -> 2026-03-27 | pool corregido")
t0 = time_module.time()
r = run_backtest_spy_enhanced(
    params=params,
    start_date="2025-03-27",
    end_date="2026-03-27",
    num_tickers=1,
    spy_fast=50, spy_slow=200,
)
elapsed = time_module.time() - t0

if 'error' in r:
    print(f"ERROR: {r['error']}")
else:
    spy_bh = r.get('spy_buyhold_return', 0) or 0
    alpha = round(r['total_return_pct'] - spy_bh, 2)
    print(f"Ret: {r['total_return_pct']:.2f}% | SPY B&H: {spy_bh:.2f}% | Alpha: {alpha:.2f}%")
    print(f"Sharpe: {r['sharpe_ratio']:.3f} | MaxDD: {r['max_drawdown_pct']:.1f}% | "
          f"WR: {r['win_rate']:.1f}% | PF: {r['profit_factor']:.2f} | Trades: {r['total_trades']}")
    print(f"Tiempo: {elapsed:.0f}s")

    # Verificar trades sospechosos
    flags = []
    for t in r.get('trades', []):
        if t['pnl_net'] > 5000 or t['pnl_net'] < -5000:
            flags.append(f"  !! PnL={t['pnl_net']:.0f} {t['ticker']} {t['date']}")
        if t.get('entry_time') and t.get('exit_time'):
            ed = pd.to_datetime(t['entry_time']).date()
            xd = pd.to_datetime(t['exit_time']).date()
            if ed != xd:
                flags.append(f"  !! OVERNIGHT {t['ticker']} {ed}->{xd}")
    if flags:
        print("\nTRADES SOSPECHOSOS:")
        for f in flags:
            print(f)
    else:
        print("\nSin trades sospechosos.")
