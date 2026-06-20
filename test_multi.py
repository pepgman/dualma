"""
Comparar single vs multi ticker (1 ano)
Ejecutar: python test_multi.py
"""

import time as time_module
import pandas as pd
from engine import get_connection, get_date_range
from engine_spy import run_backtest_spy_enhanced
from config import STRATEGY_DEFAULTS

BASE = {**STRATEGY_DEFAULTS,
    'fast_period': 60, 'slow_period': 195, 'risk_per_trade': 0.03,
    'atr_multiplier': 2.5, 'enable_protection': False,
    'enable_pullback': False, 'cutoff_time': '14:30',
}

TESTS = [
    {"name": "top 1", "num": 1},
    {"name": "top 2", "num": 2},
    {"name": "top 3", "num": 3},
    {"name": "top 5", "num": 5},
]

print("SINGLE vs MULTI TICKER | 60/195 3% | 2025-03-27 -> 2026-03-27\n")

for test in TESTS:
    print(f"{test['name']} ...", end=" ", flush=True)
    t0 = time_module.time()
    r = run_backtest_spy_enhanced(
        params=BASE,
        start_date="2025-03-27",
        end_date="2026-03-27",
        num_tickers=test['num'],
        spy_fast=50, spy_slow=200,
    )
    elapsed = time_module.time() - t0

    if 'error' in r:
        print(f"ERROR: {r['error']}")
        continue

    spy_bh = r.get('spy_buyhold_return', 0) or 0
    alpha = round(r['total_return_pct'] - spy_bh, 2)

    # Check sospechosos
    flags = []
    for t in r.get('trades', []):
        if t['pnl_net'] > 5000 or t['pnl_net'] < -5000:
            flags.append(f"PnL={t['pnl_net']:.0f} {t['ticker']}")
        if t.get('entry_time') and t.get('exit_time'):
            ed = pd.to_datetime(t['entry_time']).date()
            xd = pd.to_datetime(t['exit_time']).date()
            if ed != xd:
                flags.append(f"OVERNIGHT {t['ticker']} {ed}->{xd}")

    flag = " !!" if flags else ""
    print(f"Ret:{r['total_return_pct']:.2f}% Alpha:{alpha:.2f}% Sharpe:{r['sharpe_ratio']:.3f} "
          f"DD:{r['max_drawdown_pct']:.1f}% WR:{r['win_rate']:.1f}% PF:{r['profit_factor']:.2f} "
          f"Trades:{r['total_trades']} ({elapsed:.0f}s){flag}")
    if flags:
        for f in flags:
            print(f"  !! {f}")
