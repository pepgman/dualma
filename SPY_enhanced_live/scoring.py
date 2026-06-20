# =============================================================================
# SPY Enhanced Live — modules/scoring.py
# Score diario D-1 para selección de ticker.
# Replica _score_from_rows() de engine.py exactamente.
# =============================================================================

import logging
import json
import pandas as pd
import numpy as np
from typing import Optional, Dict, Tuple, List

from config import SCORE_WEIGHTS, DUCKDB_PATH

logger = logging.getLogger(__name__)


def score_from_rows(rows_by_ticker: Dict[str, Dict]) -> Tuple[Optional[pd.DataFrame], Optional[str], Optional[float]]:
    """
    Calcula scores normalizados para selección de ticker.
    Idéntico a engine.py _score_from_rows() lines 248-291.

    Args:
        rows_by_ticker: {ticker: {adx, volume, vol_sma, sma_fast, sma_slow, close}}

    Returns:
        (df_scores, best_ticker, best_score) or (None, None, None)
    """
    scores = []
    for ticker, row in rows_by_ticker.items():
        adx_val = row.get('adx')
        sma_fast = row.get('sma_fast')
        sma_slow = row.get('sma_slow')
        close = row.get('close')
        volume = row.get('volume')
        vol_sma = row.get('vol_sma')

        if any(v is None or (isinstance(v, float) and np.isnan(v))
               for v in [adx_val, sma_fast, sma_slow]):
            continue

        vol_relative = volume / vol_sma if vol_sma and vol_sma > 0 else 0
        momentum = abs(sma_fast - sma_slow) / close * 100 if close > 0 else 0

        scores.append({
            'ticker': ticker,
            'adx': adx_val,
            'vol_relative': vol_relative,
            'momentum': momentum,
        })

    if not scores:
        return None, None, None

    df_scores = pd.DataFrame(scores)

    # Min-max normalization — idéntico a engine.py lines 274-280
    for col in ['adx', 'vol_relative', 'momentum']:
        col_min = df_scores[col].min()
        col_max = df_scores[col].max()
        if col_max > col_min:
            df_scores[f'{col}_norm'] = (df_scores[col] - col_min) / (col_max - col_min)
        else:
            df_scores[f'{col}_norm'] = 0

    # Weighted score — idéntico a engine.py lines 282-287
    w = SCORE_WEIGHTS
    df_scores['score'] = (
        df_scores['adx_norm'] * w['adx'] +
        df_scores['vol_relative_norm'] * w['volume_relative'] +
        df_scores['momentum_norm'] * w['momentum']
    )

    df_scores = df_scores.sort_values('score', ascending=False).reset_index(drop=True)
    best = df_scores.iloc[0]
    return df_scores, best['ticker'], round(float(best['score']), 4)


def compute_scores_from_duckdb(target_date, trading_days: List) -> Tuple[Optional[pd.DataFrame], Optional[str], Optional[float]]:
    """
    Calcula scores usando datos del DÍA ANTERIOR (D-1) desde DuckDB.
    Replica compute_daily_scores_prev_day() de engine.py lines 311-345.

    Args:
        target_date: fecha actual (se usarán datos D-1)
        trading_days: lista ordenada de días de trading

    Returns:
        (df_scores, best_ticker, best_score)
    """
    import duckdb
    from modules.indicators import add_indicators
    from config import STRATEGY

    try:
        idx = trading_days.index(target_date)
    except ValueError:
        logger.warning(f"Fecha {target_date} no encontrada en trading_days")
        return None, None, None

    if idx == 0:
        logger.warning("Primer día — no hay D-1 para calcular score")
        return None, None, None

    prev_date = trading_days[idx - 1]
    logger.info(f"Calculando scores con datos de D-1 = {prev_date}")

    con = duckdb.connect(DUCKDB_PATH, read_only=True)

    # Obtener pool de tickers
    try:
        tickers = [r[0] for r in con.execute(
            "SELECT ticker FROM universe WHERE in_top50 = true"
        ).fetchall()]
    except Exception:
        logger.error("Error leyendo universe de DuckDB")
        con.close()
        return None, None, None

    # Necesitamos lookback suficiente para calcular indicadores
    from datetime import timedelta
    lookback_date = prev_date - timedelta(days=20)

    params = {
        'fast_period': STRATEGY['fast_period'],
        'slow_period': STRATEGY['slow_period'],
        'vol_period': STRATEGY['vol_period'],
        'adx_period': STRATEGY['adx_period'],
        'atr_period': STRATEGY['atr_period'],
    }

    rows_by_ticker = {}
    for ticker in tickers:
        try:
            df = con.execute("""
                SELECT ts, open, high, low, close, volume, date_et, time_min_et
                FROM prices_1min
                WHERE ticker = ?
                  AND date_et >= ?
                  AND date_et <= ?
                  AND time_min_et >= 570
                  AND time_min_et < 960
                ORDER BY ts
            """, [ticker, lookback_date, prev_date]).fetchdf()

            if len(df) < params['slow_period'] + 10:
                continue

            df = add_indicators(df, params)
            prev_data = df[df['date_et'] == prev_date] if 'date_et' in df.columns else df
            if prev_data.empty:
                continue

            last_row = prev_data.iloc[-1]
            rows_by_ticker[ticker] = {
                'adx': last_row['adx'],
                'volume': last_row['volume'],
                'vol_sma': last_row['vol_sma'],
                'sma_fast': last_row['sma_fast'],
                'sma_slow': last_row['sma_slow'],
                'close': last_row['close'],
            }
        except Exception as e:
            logger.warning(f"Error procesando {ticker}: {e}")
            continue

    con.close()
    logger.info(f"Tickers con datos válidos: {len(rows_by_ticker)}/{len(tickers)}")

    return score_from_rows(rows_by_ticker)
