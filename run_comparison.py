"""
================================================================================
BACKTEST COMPARATIVO — Antes vs Después de correcciones C1 + C3
================================================================================
Ejecuta los siguientes tests:

  1. SPY Enhanced + protección 50/200 (5 años, params optimizados)
  2. SPY Enhanced SIN protección (5 años, params optimizados)
  3. Momentum solo - Single Ticker (5 años, params optimizados)
  4. Momentum solo - Multi Top 3 (5 años, params optimizados)

Los resultados se comparan con los números del backtest original
(con look-ahead en scoring y sin cutoff).

USO:
  cd C:\dualma
  1. Renombrar engine.py y engine_spy.py originales como backup
  2. Copiar los nuevos engine.py y engine_spy.py
  3. python run_comparison.py

================================================================================
"""

import sys
import json
from datetime import date

# Parámetros optimizados (de la spec, walk-forward validated)
OPTIMIZED_PARAMS = {
    "fast_period": 90,
    "slow_period": 300,
    "atr_period": 14,
    "atr_multiplier": 2.5,
    "adx_period": 14,
    "adx_threshold": 20,
    "vol_period": 20,
    "vol_multiplier": 1.2,
    "risk_per_trade": 0.03,       # 3% de riesgo
    "max_positions": 5,
    "initial_capital": 10000,
    "commission_per_share": 0.005,
    "slippage_pct": 0.0005,
    "enable_pullback": False,
}

# Rango de 5 años
START = "2021-04-01"
END = "2026-03-27"

# Resultados anteriores (con look-ahead) para comparar
PREVIOUS_RESULTS = {
    "SPY Enhanced + protección": {
        "total_return_pct": 112.68,
        "cagr_pct": 16.40,
        "max_drawdown_pct": 19.5,
        "sharpe_ratio": 1.16,
        "total_trades": 103,
        "win_rate": 60.2,
        "profit_factor": 3.72,
    },
    "Momentum Multi Top 3": {
        "total_return_pct": 90.55,
        "cagr_pct": 13.85,
        "max_drawdown_pct": 2.4,
        "sharpe_ratio": 2.52,
        "total_trades": 266,
    },
    "Momentum Single Ticker": {
        "total_return_pct": 195.53,
        "cagr_pct": 24.37,
        "max_drawdown_pct": 5.8,
        "sharpe_ratio": 1.77,
    },
}


def progress(pct, msg):
    """Callback de progreso simple."""
    print(f"  [{pct:3d}%] {msg}", end='\r')
    if pct >= 100:
        print()


def format_comparison(name, new_metrics, old_metrics=None):
    """Formatea resultados con comparación lado a lado."""
    lines = []
    lines.append(f"\n{'='*70}")
    lines.append(f"  {name}")
    lines.append(f"{'='*70}")

    keys = [
        ("total_return_pct", "Retorno Total (%)", "{:.2f}"),
        ("cagr_pct", "CAGR (%)", "{:.2f}"),
        ("max_drawdown_pct", "Max Drawdown (%)", "{:.2f}"),
        ("sharpe_ratio", "Sharpe Ratio", "{:.3f}"),
        ("total_trades", "Total Trades", "{:d}"),
        ("win_rate", "Win Rate (%)", "{:.2f}"),
        ("profit_factor", "Profit Factor", "{:.2f}"),
        ("final_capital", "Capital Final ($)", "{:.2f}"),
    ]

    if old_metrics:
        lines.append(f"  {'Métrica':<22} {'NUEVO':>12} {'ANTERIOR':>12} {'DELTA':>12}")
        lines.append(f"  {'-'*22} {'-'*12} {'-'*12} {'-'*12}")
    else:
        lines.append(f"  {'Métrica':<22} {'VALOR':>12}")
        lines.append(f"  {'-'*22} {'-'*12}")

    for key, label, fmt in keys:
        new_val = new_metrics.get(key)
        if new_val is None:
            continue

        new_str = fmt.format(int(new_val) if fmt == "{:d}" else new_val)

        if old_metrics and key in old_metrics:
            old_val = old_metrics[key]
            old_str = fmt.format(int(old_val) if fmt == "{:d}" else old_val)
            delta = new_val - old_val
            delta_str = f"{delta:+.2f}"
            lines.append(f"  {label:<22} {new_str:>12} {old_str:>12} {delta_str:>12}")
        else:
            lines.append(f"  {label:<22} {new_str:>12}")

    # Métricas extra de SPY Enhanced
    if "days_in_spy" in new_metrics:
        lines.append(f"  {'Días en SPY':<22} {new_metrics['days_in_spy']:>12}")
        lines.append(f"  {'Días en Cash':<22} {new_metrics['days_in_cash']:>12}")
    if "spy_buyhold_return" in new_metrics and new_metrics['spy_buyhold_return']:
        lines.append(f"  {'SPY Buy&Hold (%)':<22} {new_metrics['spy_buyhold_return']:>12.2f}")
        alpha = new_metrics['total_return_pct'] - new_metrics['spy_buyhold_return']
        lines.append(f"  {'Alpha vs SPY (%)':<22} {alpha:>12.2f}")

    return '\n'.join(lines)


def run_all():
    """Ejecuta todos los backtests y muestra comparación."""

    # Importar motores (deben estar en el path)
    try:
        from engine import run_backtest, run_backtest_multi
        from engine_spy import run_backtest_spy_enhanced
    except ImportError as e:
        print(f"Error de importación: {e}")
        print("Asegúrate de ejecutar desde el directorio C:\\dualma con los archivos corregidos.")
        sys.exit(1)

    results = {}

    # ==========================================
    # TEST 1: SPY Enhanced + protección 50/200
    # ==========================================
    print("\n" + "="*70)
    print("  TEST 1: SPY Enhanced + protección 50/200 (5 años)")
    print("="*70)
    params1 = {**OPTIMIZED_PARAMS, "enable_protection": True}
    r1 = run_backtest_spy_enhanced(
        params=params1,
        start_date=START,
        end_date=END,
        num_tickers=1,
        spy_fast=50,
        spy_slow=200,
        progress_callback=progress,
    )
    if 'error' in r1:
        print(f"  ERROR: {r1['error']}")
    else:
        results["SPY Enhanced + protección"] = r1
        print(format_comparison(
            "SPY Enhanced + protección 50/200",
            r1,
            PREVIOUS_RESULTS.get("SPY Enhanced + protección"),
        ))

    # ==========================================
    # TEST 2: SPY Enhanced SIN protección
    # ==========================================
    print("\n" + "="*70)
    print("  TEST 2: SPY Enhanced SIN protección (5 años)")
    print("="*70)
    params2 = {**OPTIMIZED_PARAMS, "enable_protection": False}
    r2 = run_backtest_spy_enhanced(
        params=params2,
        start_date=START,
        end_date=END,
        num_tickers=1,
        progress_callback=progress,
    )
    if 'error' in r2:
        print(f"  ERROR: {r2['error']}")
    else:
        results["SPY Enhanced SIN protección"] = r2
        print(format_comparison(
            "SPY Enhanced SIN protección (5 años — PRIMERA VEZ)",
            r2,
        ))

    # ==========================================
    # TEST 3: Momentum solo — Multi Top 3
    # ==========================================
    print("\n" + "="*70)
    print("  TEST 3: Momentum solo — Multi Ticker Top 3 (5 años)")
    print("="*70)
    params3 = {**OPTIMIZED_PARAMS}
    r3 = run_backtest_multi(
        params=params3,
        start_date=START,
        end_date=END,
        num_tickers=3,
        progress_callback=progress,
    )
    if 'error' in r3:
        print(f"  ERROR: {r3['error']}")
    else:
        results["Momentum Multi Top 3"] = r3
        print(format_comparison(
            "Momentum Multi Ticker Top 3",
            r3,
            PREVIOUS_RESULTS.get("Momentum Multi Top 3"),
        ))

    # ==========================================
    # TEST 4: Momentum solo — Single Ticker
    # ==========================================
    print("\n" + "="*70)
    print("  TEST 4: Momentum solo — Single Ticker (5 años)")
    print("="*70)
    params4 = {**OPTIMIZED_PARAMS}
    r4 = run_backtest(
        params=params4,
        start_date=START,
        end_date=END,
        progress_callback=progress,
    )
    if 'error' in r4:
        print(f"  ERROR: {r4['error']}")
    else:
        results["Momentum Single Ticker"] = r4
        print(format_comparison(
            "Momentum Single Ticker",
            r4,
            PREVIOUS_RESULTS.get("Momentum Single Ticker"),
        ))

    # ==========================================
    # RESUMEN FINAL
    # ==========================================
    print("\n\n" + "="*70)
    print("  RESUMEN COMPARATIVO — TODOS LOS TESTS")
    print("="*70)

    header = f"  {'Config':<32} {'Retorno':>8} {'CAGR':>7} {'MaxDD':>7} {'Sharpe':>7} {'Trades':>7}"
    print(header)
    print(f"  {'-'*32} {'-'*8} {'-'*7} {'-'*7} {'-'*7} {'-'*7}")

    for name, r in results.items():
        if 'error' not in r:
            print(f"  {name:<32} {r['total_return_pct']:>7.1f}% {r['cagr_pct']:>6.1f}% {r['max_drawdown_pct']:>6.1f}% {r['sharpe_ratio']:>7.3f} {r['total_trades']:>7d}")

    # Referencia: resultados anteriores
    print(f"\n  {'--- RESULTADOS ANTERIORES (con look-ahead) ---':^70}")
    print(header)
    print(f"  {'-'*32} {'-'*8} {'-'*7} {'-'*7} {'-'*7} {'-'*7}")
    for name, r in PREVIOUS_RESULTS.items():
        trades = r.get('total_trades', '?')
        trades_str = f"{trades:>7d}" if isinstance(trades, (int, float)) else f"{trades:>7}"
        print(f"  {name:<32} {r['total_return_pct']:>7.1f}% {r['cagr_pct']:>6.1f}% {r['max_drawdown_pct']:>6.1f}% {r['sharpe_ratio']:>7.3f} {trades_str}")

    print("\n" + "="*70)
    print("  INTERPRETACIÓN")
    print("="*70)
    print("""
  Si los nuevos resultados son:
    - Similar (delta < 5%):  El look-ahead no aportaba mucho. La estrategia es robusta.
    - Caída moderada (5-15%): El look-ahead inflaba algo. La estrategia sigue siendo viable.
    - Caída fuerte (>15%):   El alpha venía principalmente del look-ahead. Replantear.

  El cutoff de 14:30 puede reducir el número de trades pero mejorar la calidad.
  Menos trades con mejor win rate = estrategia más sólida para live.
    """)

    # Guardar resultados en JSON
    output = {}
    for name, r in results.items():
        if 'error' not in r:
            output[name] = {
                k: r[k] for k in [
                    'total_return_pct', 'cagr_pct', 'max_drawdown_pct',
                    'sharpe_ratio', 'total_trades', 'win_rate', 'profit_factor',
                    'final_capital',
                ] if k in r
            }
    
    with open('comparison_results.json', 'w') as f:
        json.dump(output, f, indent=2)
    print("  Resultados guardados en comparison_results.json")


if __name__ == "__main__":
    run_all()
