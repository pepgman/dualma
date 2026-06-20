"""
VERIFY.PY — Verificación rápida (1 año, combinaciones esenciales)
Ejecutar: python verify.py
"""

import sys
import time as time_module
import pandas as pd
from engine import get_connection, get_date_range
from engine_spy import run_backtest_spy_enhanced

PERIOD_START = "2025-03-27"
PERIOD_END = "2026-03-27"

BASE = {
    'adx_threshold': 20,
    'vol_multiplier': 1.2,
    'max_positions': 5,
    'initial_capital': 10000,
    'commission_per_share': 0.005,
    'slippage_pct': 0.0005,
    'enable_pullback': False,
    'cutoff_time': '14:30',
}

TESTS = [
    # SMA comparisons (sin proteccion)
    {"name": "60/195 1% noprot",  "p": {**BASE, 'fast_period': 60,  'slow_period': 195, 'risk_per_trade': 0.01, 'atr_multiplier': 2.5, 'enable_protection': False}, "sf": 50, "ss": 200},
    {"name": "60/195 3% noprot",  "p": {**BASE, 'fast_period': 60,  'slow_period': 195, 'risk_per_trade': 0.03, 'atr_multiplier': 2.5, 'enable_protection': False}, "sf": 50, "ss": 200},
    {"name": "90/300 1% noprot",  "p": {**BASE, 'fast_period': 90,  'slow_period': 300, 'risk_per_trade': 0.01, 'atr_multiplier': 2.5, 'enable_protection': False}, "sf": 50, "ss": 200},
    {"name": "90/300 3% noprot",  "p": {**BASE, 'fast_period': 90,  'slow_period': 300, 'risk_per_trade': 0.03, 'atr_multiplier': 2.5, 'enable_protection': False}, "sf": 50, "ss": 200},
    # Proteccion on/off
    {"name": "90/300 3% prot50/200", "p": {**BASE, 'fast_period': 90, 'slow_period': 300, 'risk_per_trade': 0.03, 'atr_multiplier': 2.5, 'enable_protection': True}, "sf": 50, "ss": 200},
]

def run_all():
    print(f"VERIFICACION RAPIDA | {PERIOD_START} -> {PERIOD_END} | {len(TESTS)} tests")
    print()

    con = get_connection()
    db_min, db_max = get_date_range(con)
    con.close()
    print(f"BD: {db_min} -> {db_max}")

    results = []
    for i, test in enumerate(TESTS):
        print(f"\n[{i+1}/{len(TESTS)}] {test['name']} ...", end=" ", flush=True)
        t0 = time_module.time()
        try:
            r = run_backtest_spy_enhanced(
                params=test['p'],
                start_date=PERIOD_START,
                end_date=PERIOD_END,
                num_tickers=1,
                spy_fast=test['sf'],
                spy_slow=test['ss'],
            )
            elapsed = time_module.time() - t0

            if 'error' in r:
                print(f"ERROR: {r['error']}")
                continue

            # Detectar trades sospechosos
            flags = []
            for t in r.get('trades', []):
                if t['pnl_net'] > 5000 or t['pnl_net'] < -5000:
                    flags.append(f"PnL={t['pnl_net']:.0f} {t['ticker']} {t['date']}")
                if t.get('entry_time') and t.get('exit_time'):
                    ed = pd.to_datetime(t['entry_time']).date()
                    xd = pd.to_datetime(t['exit_time']).date()
                    if ed != xd:
                        flags.append(f"OVERNIGHT {t['ticker']} {ed}->{xd}")

            row = {
                'name': test['name'],
                'ret': r['total_return_pct'],
                'sharpe': r['sharpe_ratio'],
                'dd': r['max_drawdown_pct'],
                'wr': r['win_rate'],
                'pf': r['profit_factor'],
                'trades': r['total_trades'],
                'cagr': r['cagr_pct'],
                'spy_bh': r.get('spy_buyhold_return', 0) or 0,
                'alpha': round(r['total_return_pct'] - (r.get('spy_buyhold_return', 0) or 0), 2),
                'flags': flags,
            }
            results.append(row)
            print(f"Ret:{row['ret']:.2f}% Sharpe:{row['sharpe']:.3f} DD:{row['dd']:.1f}% "
                  f"WR:{row['wr']:.1f}% PF:{row['pf']:.2f} Trades:{row['trades']} "
                  f"Alpha:{row['alpha']:.2f}% ({elapsed:.0f}s)")
            if flags:
                for f in flags:
                    print(f"  !! {f}")

        except Exception as e:
            print(f"EXCEPTION: {e}")

    # Resumen
    print(f"\n{'='*90}")
    h = f"{'Config':<25} {'Ret%':>7} {'Sharpe':>7} {'MaxDD%':>7} {'WR%':>6} {'PF':>6} {'Trd':>5} {'Alpha%':>7}"
    print(h)
    print("-" * len(h))
    for r in sorted(results, key=lambda x: x['sharpe'], reverse=True):
        flag = " !!" if r['flags'] else ""
        print(f"{r['name']:<25} {r['ret']:>7.2f} {r['sharpe']:>7.3f} {r['dd']:>7.1f} "
              f"{r['wr']:>6.1f} {r['pf']:>6.2f} {r['trades']:>5d} {r['alpha']:>7.2f}{flag}")
    if results:
        print(f"\nSPY B&H: {results[0]['spy_bh']:.2f}%")

if __name__ == '__main__':
    run_all()
