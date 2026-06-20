"""
================================================================================
TEST_FAST_SMAS.PY — Prueba rápida de SMAs cortas con escaneo intradía
================================================================================
Prueba múltiples combinaciones de SMAs en H2 2021 (alcista) y H1 2022 (bajista).

USO:
    cd C:\dualma
    python test_fast_smas.py
================================================================================
"""

import sys
import time

def progress(pct, msg):
    print(f"    [{pct:3d}%] {msg}", end='\r')
    if pct >= 100:
        print()

def main():
    try:
        from engine_scan import run_backtest_scan
    except ImportError as e:
        print(f"Error: {e}")
        sys.exit(1)

    # Combinaciones de SMAs a probar
    sma_combos = [
        (10, 30),
        (15, 45),
        (20, 60),
        (30, 90),
        (45, 135),
        (60, 180),
    ]

    # Periodos de prueba
    periods = [
        ("H2 2021 (alcista)", "2021-07-01", "2021-12-31"),
        ("H1 2022 (bajista)", "2022-01-01", "2022-06-30"),
    ]

    # Parámetros fijos
    base_params = {
        'risk_per_trade': 0.03,
        'max_positions': 3,
        'atr_multiplier': 2.5,
        'adx_threshold': 20,
        'vol_multiplier': 1.2,
        'enable_protection': False,
        'enable_pullback': False,
    }

    all_results = []

    for period_name, start, end in periods:
        print(f"\n{'=' * 80}")
        print(f"  {period_name}")
        print(f"{'=' * 80}")

        header = (
            f"  {'SMA':<10} {'Ret%':>7} {'MaxDD%':>7} {'Sharpe':>7}"
            f" {'Trades':>7} {'WinR%':>7} {'PF':>7}"
            f" {'FinDia%':>8} {'SPY%':>7} {'Alpha':>7}"
        )
        print(header)
        print(f"  {'-' * 10} {'-' * 7} {'-' * 7} {'-' * 7} {'-' * 7} {'-' * 7} {'-' * 7} {'-' * 8} {'-' * 7} {'-' * 7}")

        for fast, slow in sma_combos:
            params = {
                **base_params,
                'fast_period': fast,
                'slow_period': slow,
            }

            t0 = time.time()
            r = run_backtest_scan(
                params=params,
                start_date=start,
                end_date=end,
                progress_callback=None,  # Sin progreso para no ensuciar la tabla
            )
            elapsed = time.time() - t0

            if 'error' in r:
                print(f"  {fast}/{slow:<6} ERROR: {r['error']}")
                continue

            # Calcular % de fin_de_dia
            fin_dia = r.get('exit_reasons', {}).get('fin_de_dia', 0)
            fin_dia_pct = (fin_dia / r['total_trades'] * 100) if r['total_trades'] > 0 else 0

            spy_ret = r.get('spy_buyhold_return', 0) or 0
            alpha = r.get('alpha_vs_spy', 0) or 0

            print(
                f"  {fast}/{slow:<6}"
                f" {r['total_return_pct']:>7.1f}"
                f" {r['max_drawdown_pct']:>7.1f}"
                f" {r['sharpe_ratio']:>7.3f}"
                f" {r['total_trades']:>7d}"
                f" {r['win_rate']:>7.1f}"
                f" {r['profit_factor']:>7.2f}"
                f" {fin_dia_pct:>7.1f}%"
                f" {spy_ret:>7.1f}"
                f" {alpha:>7.1f}"
                f"  ({elapsed:.0f}s)"
            )

            all_results.append({
                'period': period_name,
                'fast': fast,
                'slow': slow,
                'return': r['total_return_pct'],
                'max_dd': r['max_drawdown_pct'],
                'sharpe': r['sharpe_ratio'],
                'trades': r['total_trades'],
                'win_rate': r['win_rate'],
                'pf': r['profit_factor'],
                'fin_dia_pct': round(fin_dia_pct, 1),
                'alpha': alpha,
            })

    # Resumen: mejores por periodo
    print(f"\n\n{'=' * 80}")
    print(f"  RESUMEN — Mejores combinaciones por Sharpe")
    print(f"{'=' * 80}")

    for period_name, _, _ in periods:
        period_results = [r for r in all_results if r['period'] == period_name]
        if not period_results:
            continue
        best = max(period_results, key=lambda x: x['sharpe'])
        print(f"\n  {period_name}:")
        print(f"    Mejor SMA: {best['fast']}/{best['slow']}")
        print(f"    Retorno: {best['return']:.1f}% | Sharpe: {best['sharpe']:.3f} | "
              f"Win Rate: {best['win_rate']:.1f}% | PF: {best['pf']:.2f} | "
              f"Alpha: {best['alpha']:.1f}%")

    # Buscar la que funciona en AMBOS periodos
    print(f"\n  {'=' * 60}")
    print(f"  Consistencia: combinaciones que funcionan en ambos periodos")
    print(f"  {'=' * 60}")

    for fast, slow in sma_combos:
        results_per_period = [
            r for r in all_results if r['fast'] == fast and r['slow'] == slow
        ]
        if len(results_per_period) < 2:
            continue

        avg_sharpe = sum(r['sharpe'] for r in results_per_period) / len(results_per_period)
        avg_alpha = sum(r['alpha'] for r in results_per_period) / len(results_per_period)
        both_positive = all(r['sharpe'] > 0 for r in results_per_period)

        status = "OK" if both_positive else "NO"
        print(
            f"  {fast}/{slow:<6}"
            f"  Sharpe medio: {avg_sharpe:>7.3f}"
            f"  Alpha medio: {avg_alpha:>7.1f}%"
            f"  [{status}]"
        )


if __name__ == "__main__":
    main()
