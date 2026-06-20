"""
60/195 3%: sin proteccion vs con proteccion 50/200 en 3 periodos
Ejecutar: python verify3.py
"""

import time as time_module
import pandas as pd
from engine import get_connection, get_date_range
from engine_spy import run_backtest_spy_enhanced

BASE = {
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
}

CONFIGS = [
    {"name": "sin prot", "p": {**BASE, 'enable_protection': False}, "sf": 50, "ss": 200},
    {"name": "prot 50/200", "p": {**BASE, 'enable_protection': True}, "sf": 50, "ss": 200},
]

PERIODS = [
    ("2021-04-01", "2022-12-31", "2021-2022 (bear)"),
    ("2023-01-01", "2024-06-30", "2023-H1 2024 (bull)"),
    ("2024-07-01", "2026-03-27", "H2 2024-2026 (mix)"),
]

def run_test(config, start, end):
    r = run_backtest_spy_enhanced(
        params=config['p'],
        start_date=start,
        end_date=end,
        num_tickers=1,
        spy_fast=config['sf'],
        spy_slow=config['ss'],
    )
    if 'error' in r:
        return None
    flags = []
    for t in r.get('trades', []):
        if t['pnl_net'] > 5000 or t['pnl_net'] < -5000:
            flags.append(f"PnL={t['pnl_net']:.0f} {t['ticker']}")
        if t.get('entry_time') and t.get('exit_time'):
            ed = pd.to_datetime(t['entry_time']).date()
            xd = pd.to_datetime(t['exit_time']).date()
            if ed != xd:
                flags.append(f"OVERNIGHT {t['ticker']} {ed}->{xd}")
    return {
        'ret': r['total_return_pct'],
        'sharpe': r['sharpe_ratio'],
        'dd': r['max_drawdown_pct'],
        'wr': r['win_rate'],
        'pf': r['profit_factor'],
        'trades': r['total_trades'],
        'spy_bh': r.get('spy_buyhold_return', 0) or 0,
        'alpha': round(r['total_return_pct'] - (r.get('spy_buyhold_return', 0) or 0), 2),
        'days_spy': r.get('days_in_spy', 0),
        'days_cash': r.get('days_in_cash', 0),
        'flags': flags,
    }

def main():
    print("60/195 3%: PROTECCION ON vs OFF | 3 periodos")
    print()
    con = get_connection()
    db_min, db_max = get_date_range(con)
    con.close()
    print(f"BD: {db_min} -> {db_max}")

    all_results = []
    for config in CONFIGS:
        for start, end, label in PERIODS:
            name = f"{config['name']} | {label}"
            print(f"\n{name} ...", end=" ", flush=True)
            t0 = time_module.time()
            try:
                r = run_test(config, start, end)
                elapsed = time_module.time() - t0
                if r is None:
                    print("ERROR")
                    continue
                r['name'] = name
                all_results.append(r)
                flag = " !!" if r['flags'] else ""
                print(f"Ret:{r['ret']:.2f}% Sharpe:{r['sharpe']:.3f} DD:{r['dd']:.1f}% "
                      f"Alpha:{r['alpha']:.2f}% SPY:{r['days_spy']}d Cash:{r['days_cash']}d ({elapsed:.0f}s){flag}")
                if r['flags']:
                    for f in r['flags']:
                        print(f"  !! {f}")
            except Exception as e:
                print(f"EXCEPTION: {e}")

    print(f"\n\n{'='*110}")
    h = f"{'Config':<45} {'Ret%':>7} {'SPY%':>7} {'Alpha%':>7} {'Sharpe':>7} {'MaxDD%':>7} {'WR%':>6} {'PF':>6} {'Trd':>5} {'dSPY':>5} {'dCash':>5}"
    print(h)
    print("-" * len(h))
    for r in all_results:
        flag = " !!" if r['flags'] else ""
        print(f"{r['name']:<45} {r['ret']:>7.2f} {r['spy_bh']:>7.2f} {r['alpha']:>7.2f} "
              f"{r['sharpe']:>7.3f} {r['dd']:>7.1f} {r['wr']:>6.1f} {r['pf']:>6.2f} {r['trades']:>5d} "
              f"{r['days_spy']:>5d} {r['days_cash']:>5d}{flag}")

if __name__ == '__main__':
    main()
