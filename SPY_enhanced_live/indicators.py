# =============================================================================
# SPY Enhanced Live — modules/indicators.py
# SMA, ATR, ADX, crossover — idéntico a engine.py del backtest.
# =============================================================================

import numpy as np
import pandas as pd
import logging

logger = logging.getLogger(__name__)


def calculate_sma(series: pd.Series, period: int) -> pd.Series:
    """SMA — idéntico a engine.py line 107-108."""
    return series.rolling(window=period, min_periods=period).mean()


def calculate_atr(high: pd.Series, low: pd.Series, close: pd.Series,
                  period: int) -> pd.Series:
    """ATR (SMA-based) — idéntico a engine.py lines 110-117."""
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(window=period, min_periods=period).mean()


def calculate_adx(high: pd.Series, low: pd.Series, close: pd.Series,
                  period: int) -> pd.Series:
    """
    ADX (SMA-based, not Wilder) — idéntico a engine.py lines 119-148.
    NOTA: El backtest usa SMA en vez de Wilder smoothing para ADX.
    Esto es un "problema conocido NO corregido" (#2 en HANDOFF).
    Mantenemos SMA para que live = backtest exacto.
    """
    prev_high = high.shift(1)
    prev_low = low.shift(1)
    prev_close = close.shift(1)

    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)

    up_move = high - prev_high
    down_move = prev_low - low

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=high.index,
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=high.index,
    )

    atr_s = tr.rolling(window=period, min_periods=period).mean()
    plus_di = 100 * (plus_dm.rolling(period, min_periods=period).mean() / atr_s)
    minus_di = 100 * (minus_dm.rolling(period, min_periods=period).mean() / atr_s)

    dx = 100 * ((plus_di - minus_di).abs() / (plus_di + minus_di))
    dx = dx.replace([np.inf, -np.inf], 0).fillna(0)
    return dx.rolling(window=period, min_periods=period).mean()


def calculate_crossover(sma_fast: pd.Series, sma_slow: pd.Series) -> pd.Series:
    """
    Crossover signal — idéntico a engine.py lines 168-172.
    +1 = fast crosses above slow (bullish)
    -1 = fast crosses below slow (bearish)
     0 = no cross
    """
    fast_above = (sma_fast > sma_slow).fillna(False).astype(bool)
    fast_above_prev = fast_above.shift(1, fill_value=False)
    crossover = pd.Series(0, index=sma_fast.index)
    crossover.loc[fast_above & ~fast_above_prev] = 1
    crossover.loc[~fast_above & fast_above_prev] = -1
    return crossover


def resample_to_15min(df: pd.DataFrame) -> pd.DataFrame:
    """
    Resample 1min bars to 15min — idéntico a engine.py lines 150-158.
    NOTA: usa timestamps UTC para el resample (problema conocido #3 en HANDOFF).
    Mantenemos para consistencia con backtest.
    """
    df_r = df.copy()
    df_r['ts'] = pd.to_datetime(df_r['ts'])
    df_r = df_r.set_index('ts')
    resampled = df_r.resample('15min', label='left', closed='left').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum',
    }).dropna()
    return resampled.reset_index()


def add_indicators(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    """
    Calcula todos los indicadores sobre DataFrame de barras 1min.
    Idéntico a engine.py lines 160-211.

    Input df must have: ts, open, high, low, close, volume
    Output adds: sma_fast, sma_slow, crossover, vol_sma, adx, atr, bar_date, bar_time
    """
    df = df.copy()
    df['ts'] = pd.to_datetime(df['ts'])

    # SMAs
    df['sma_fast'] = calculate_sma(df['close'], params['fast_period'])
    df['sma_slow'] = calculate_sma(df['close'], params['slow_period'])

    # Crossover
    df['crossover'] = calculate_crossover(df['sma_fast'], df['sma_slow'])

    # Volume SMA
    df['vol_sma'] = calculate_sma(df['volume'].astype(float), params['vol_period'])

    # ADX
    df['adx'] = calculate_adx(df['high'], df['low'], df['close'], params['adx_period'])

    # ATR en 15 minutos — idéntico a engine.py lines 177-191
    df_15 = resample_to_15min(df[['ts', 'open', 'high', 'low', 'close', 'volume']])
    if len(df_15) >= params['atr_period'] + 1:
        df_15['atr_15m'] = calculate_atr(
            df_15['high'], df_15['low'], df_15['close'], params['atr_period']
        )
        df_15['ts_block'] = df_15['ts']
        df['ts_block'] = df['ts'].dt.floor('15min')
        atr_map = df_15[['ts_block', 'atr_15m']].dropna()
        df = df.merge(atr_map, on='ts_block', how='left')
        df['atr_15m'] = df['atr_15m'].ffill()
        df.drop(columns=['ts_block'], inplace=True)
    else:
        df['atr_15m'] = calculate_atr(
            df['high'], df['low'], df['close'], params['atr_period']
        )

    df['atr'] = df['atr_15m']
    df.drop(columns=['atr_15m'], inplace=True, errors='ignore')

    return df
