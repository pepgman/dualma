"""
================================================================================
RUN_SCAN_BACKTEST.PY — Ejecuta la Estrategia A (Scan Intradía)
================================================================================
Ejecuta el backtest con escaneo de 50 tickers simultáneos.
Compara contra SPY Buy & Hold.

USO:
  cd C:\dualma
  python run_scan_backtest.py
================================================================================
"""

import json
import sys


def progress(pct, msg):
    print(f"  [{pct:3d}%] {msg}", end='\r')
    if pct >= 100:
        print()


def main():
    try:
        from engine_scan import run_backtest_scan
    except ImportError as e:
        print(f"Error de importación: {e}")
        print("Asegúrate de que engine_scan.py está en C:\\dualma")
        sys.exit(1)

    # ==================================================
    # TEST 1: Scan intradía SIN protección (5 años)
    # ==================================================
    print("\n" + "=" * 70)
    print("  TEST 1: Scan Intradía SIN protección (5 años)")
    print("=" * 70)

    r1 = run_backtest_scan(
        params={
            'fast_period': 90,
            'slow_period': 300,
            'risk_per_trade': 0.03,
            'max_positions': 3,
            'atr_multiplier': 2.5,
            'enable_protection': False,
        },
        start_date="2021-04-01",
        end_date="2026-03-27",
        progress_callback=progress,
    )

    if 'error' in r1:
        print(f"  ERROR: {r1['error']}")
    else:
        print_results("Scan Intradía SIN protección", r1)

    # ==================================================
    # TEST 2: Scan intradía CON protección 50/200
    # ==================================================
    print("\n" + "=" * 70)
    print("  TEST 2: Scan Intradía CON protección 50/200 (5 años)")
    print("=" * 70)

    r2 = run_backtest_scan(
        params={
            'fast_period': 90,
            'slow_period': 300,
            'risk_per_trade': 0.03,
            'max_positions': 3,
            'atr_multiplier': 2.5,
            'enable_protection': True,
        },
        start_date="2021-04-01",
        end_date="2026-03-27",
        spy_fast=50,
        spy_slow=200,
        progress_callback=progress,
    )

    if 'error' in r2:
        print(f"  ERROR: {r2['error']}")
    else:
        print_results("Scan Intradía CON protección", r2)

    # ==================================================
    # RESUMEN
    # ==================================================
    print("\n" + "=" * 70)
    print("  RESUMEN COMPARATIVO")
    print("=" * 70)

    header = (
        f"  {'Config':<36} {'Retorno':>8} {'CAGR':>7} {'MaxDD':>7}"
        f" {'Sharpe':>7} {'Trades':>7} {'Señales':>8}"
    )
    print(header)
    print(f"  {'-' * 36} {'-' * 8} {'-' * 7} {'-' * 7} {'-' * 7} {'-' * 7} {'-' * 8}")

    for name, r in [("SIN protección", r1), ("CON protección", r2)]:
        if 'error' not in r:
            print(
                f"  {name:<36}"
                f" {r['total_return_pct']:>7.1f}%"
                f" {r['cagr_pct']:>6.1f}%"
                f" {r['max_drawdown_pct']:>6.1f}%"
                f" {r['sharpe_ratio']:>7.3f}"
                f" {r['total_trades']:>7d}"
                f" {r['total_signals']:>8d}"
            )

    for name, r in [("SIN protección", r1), ("CON protección", r2)]:
        if 'error' not in r and r.get('spy_buyhold_return'):
            print(f"\n  SPY Buy & Hold: {r['spy_buyhold_return']}%")
            break

    # Guardar resultados
    output = {}
    for name, r in [("scan_sin_proteccion", r1), ("scan_con_proteccion", r2)]:
        if 'error' not in r:
            output[name] = {
                k: r[k] for k in [
                    'total_return_pct', 'cagr_pct', 'max_drawdown_pct',
                    'sharpe_ratio', 'total_trades', 'win_rate',
                    'profit_factor', 'final_capital', 'total_signals',
                    'days_with_signals', 'avg_signals_per_day',
                    'exit_reasons', 'top_tickers', 'alpha_vs_spy',
                ] if k in r
            }

    with open('scan_results.json', 'w') as f:
        json.dump(output, f, indent=2, default=str)
    print("\n  Resultados guardados en scan_results.json")


def print_results(name, r):
    print(f"\n  {'=' * 60}")
    print(f"  {name}")
    print(f"  {'=' * 60}")

    print(f"  {'Retorno Total':<28} {r['total_return_pct']:>10.2f}%")
    print(f"  {'CAGR':<28} {r['cagr_pct']:>10.2f}%")
    print(f"  {'Max Drawdown':<28} {r['max_drawdown_pct']:>10.2f}%")
    print(f"  {'Sharpe Ratio':<28} {r['sharpe_ratio']:>10.3f}")
    print(f"  {'Total Trades':<28} {r['total_trades']:>10d}")
    print(f"  {'Win Rate':<28} {r['win_rate']:>10.2f}%")
    print(f"  {'Profit Factor':<28} {r['profit_factor']:>10.2f}")
    print(f"  {'Capital Final':<28} ${r['final_capital']:>10.2f}")

    if r.get('spy_buyhold_return'):
        print(f"  {'SPY Buy & Hold':<28} {r['spy_buyhold_return']:>10.2f}%")
        print(f"  {'Alpha vs SPY':<28} {r['alpha_vs_spy']:>10.2f}%")

    print(f"\n  --- Estadísticas de Escaneo ---")
    print(f"  {'Señales totales':<28} {r['total_signals']:>10d}")
    print(f"  {'Días con señales':<28} {r['days_with_signals']:>10d}")
    print(f"  {'Señales/día (media)':<28} {r['avg_signals_per_day']:>10.2f}")

    if r.get('exit_reasons'):
        print(f"\n  --- Razones de Salida ---")
        for reason, count in sorted(
            r['exit_reasons'].items(), key=lambda x: x[1], reverse=True
        ):
            print(f"  {reason:<28} {count:>10d}")

    if r.get('top_tickers'):
        print(f"\n  --- Top Tickers Operados ---")
        for ticker, count in r['top_tickers']:
            print(f"  {ticker:<28} {count:>10d} trades")

    print(f"\n  {'Días en SPY':<28} {r['days_in_spy']:>10d}")
    print(f"  {'Días en Cash':<28} {r['days_in_cash']:>10d}")


if __name__ == "__main__":
    main()
