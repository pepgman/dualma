"""
================================================================================
OPTIMIZER.PY — Optimización de parámetros
================================================================================
Grid search sobre los parámetros seleccionados:
  - fast_period (periodo SMA rápida)
  - slow_period (periodo SMA lenta)
  - atr_multiplier (distancia del trailing stop)

Maximiza: Retorno total neto
Restricción: fast_period < slow_period siempre

Se lanza desde el dashboard.
================================================================================
"""

import itertools
import pandas as pd
from config import STRATEGY_DEFAULTS, OPTIMIZATION_RANGES
from engine import run_backtest


def generate_param_grid():
    """
    Genera todas las combinaciones válidas de parámetros.
    Descarta combinaciones donde fast_period >= slow_period.
    """
    fast_range = range(
        OPTIMIZATION_RANGES['fast_period']['min'],
        OPTIMIZATION_RANGES['fast_period']['max'] + 1,
        OPTIMIZATION_RANGES['fast_period']['step'],
    )
    slow_range = range(
        OPTIMIZATION_RANGES['slow_period']['min'],
        OPTIMIZATION_RANGES['slow_period']['max'] + 1,
        OPTIMIZATION_RANGES['slow_period']['step'],
    )
    atr_values = []
    val = OPTIMIZATION_RANGES['atr_multiplier']['min']
    while val <= OPTIMIZATION_RANGES['atr_multiplier']['max']:
        atr_values.append(round(val, 1))
        val += OPTIMIZATION_RANGES['atr_multiplier']['step']

    grid = []
    for fast, slow, atr_mult in itertools.product(fast_range, slow_range, atr_values):
        if fast < slow:
            grid.append({
                'fast_period': fast,
                'slow_period': slow,
                'atr_multiplier': atr_mult,
            })

    return grid


def run_optimization(start_date, end_date, progress_callback=None):
    """
    Ejecuta el grid search completo.

    Args:
        start_date: fecha inicio del periodo de optimización
        end_date: fecha fin del periodo de optimización
        progress_callback: función(pct, msg) para reportar progreso

    Returns:
        dict con:
            'results': DataFrame con todas las combinaciones y métricas
            'best_params': dict con los mejores parámetros
            'best_metrics': dict con las métricas del mejor resultado
    """
    grid = generate_param_grid()
    total = len(grid)

    if total == 0:
        return {
            'error': 'No se generaron combinaciones válidas',
            'results': pd.DataFrame(),
            'best_params': {},
            'best_metrics': {},
        }

    results = []

    for i, param_combo in enumerate(grid):
        if progress_callback:
            pct = int((i / total) * 100)
            progress_callback(
                pct,
                f"Combinación {i+1}/{total}: "
                f"fast={param_combo['fast_period']}, "
                f"slow={param_combo['slow_period']}, "
                f"ATR×{param_combo['atr_multiplier']}"
            )

        # Merge con defaults
        params = {**STRATEGY_DEFAULTS, **param_combo}

        try:
            metrics = run_backtest(
                params=params,
                start_date=start_date,
                end_date=end_date,
                progress_callback=None,  # No reportar progreso del backtest individual
            )

            if 'error' in metrics:
                continue

            results.append({
                'fast_period': param_combo['fast_period'],
                'slow_period': param_combo['slow_period'],
                'atr_multiplier': param_combo['atr_multiplier'],
                'total_return_pct': metrics['total_return_pct'],
                'total_pnl_net': metrics['total_pnl_net'],
                'sharpe_ratio': metrics['sharpe_ratio'],
                'max_drawdown_pct': metrics['max_drawdown_pct'],
                'win_rate': metrics['win_rate'],
                'profit_factor': metrics['profit_factor'],
                'total_trades': metrics['total_trades'],
            })

        except Exception as e:
            continue

    if not results:
        return {
            'error': 'Ninguna combinación produjo resultados',
            'results': pd.DataFrame(),
            'best_params': {},
            'best_metrics': {},
        }

    df_results = pd.DataFrame(results)

    # Ordenar por retorno total neto (métrica objetivo)
    df_results = df_results.sort_values('total_pnl_net', ascending=False).reset_index(drop=True)

    # Mejor resultado
    best = df_results.iloc[0]
    best_params = {
        'fast_period': int(best['fast_period']),
        'slow_period': int(best['slow_period']),
        'atr_multiplier': float(best['atr_multiplier']),
    }
    best_metrics = {
        'total_return_pct': best['total_return_pct'],
        'total_pnl_net': best['total_pnl_net'],
        'sharpe_ratio': best['sharpe_ratio'],
        'max_drawdown_pct': best['max_drawdown_pct'],
        'win_rate': best['win_rate'],
        'profit_factor': best['profit_factor'],
        'total_trades': int(best['total_trades']),
    }

    if progress_callback:
        progress_callback(100, "Optimización completada")

    return {
        'results': df_results,
        'best_params': best_params,
        'best_metrics': best_metrics,
        'total_combinations': total,
        'valid_results': len(results),
    }
