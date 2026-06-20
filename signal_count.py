"""
Medir senales perdidas por operar solo 1 ticker.
Ejecutar: python signal_count.py
"""

import pandas as pd
from datetime import time, date
from config import STRATEGY_DEFAULTS
from engine import (
    get_connection, get_trading_days, get_ticker_pool,
    precompute_all, _score_from_rows
)

start = date(2025, 3, 27)
end = date(2026, 3, 27)

params = {**STRATEGY_DEFAULTS, 'fast_period': 60, 'slow_period': 195, 'risk_per_trade': 0.03}
cutoff = time(14, 30)

print(f"Contando senales | {start} -> {end}")
print("Cargando datos...", flush=True)

con = get_connection()
trading_days = get_trading_days(con, start, end)
ticker_pool = get_ticker_pool(con)
ticker_data = precompute_all(con, ticker_pool, start, end, params)
con.close()

print(f"Dias: {len(trading_days)} | Tickers: {len(ticker_data)}")
print("Escaneando senales...", flush=True)

def has_signal(df, d):
    today = df[df['bar_date'] == d]
    if today.empty:
        return False
    for _, row in today.iterrows():
        if row['bar_time'] >= cutoff:
            break
        if (row.get('crossover', 0) == 1
            and not pd.isna(row.get('adx', float('nan')))
            and not pd.isna(row.get('atr', float('nan')))
            and not pd.isna(row.get('vol_sma', float('nan')))
            and row['volume'] > row['vol_sma'] * params['vol_multiplier']
            and row['adx'] > params['adx_threshold']
            and row['atr'] > 0):
            return True
    return False

days_signal_top1 = 0
days_signal_top2_not1 = 0
days_signal_top3_not12 = 0
days_no_signal_any = 0
total_scored_days = 0

for day_idx, current_date in enumerate(trading_days):
    if day_idx == 0:
        continue

    prev_date = trading_days[day_idx - 1]
    rows = {}
    for ticker, df in ticker_data.items():
        prev_data = df[df['bar_date'] == prev_date]
        if prev_data.empty:
            continue
        rows[ticker] = prev_data.iloc[-1]

    df_scores, _, _ = _score_from_rows(rows)
    if df_scores.empty:
        continue

    total_scored_days += 1
    top3 = df_scores.head(3)['ticker'].tolist()

    signals = {}
    for rank, ticker in enumerate(top3):
        df_t = ticker_data.get(ticker)
        if df_t is not None:
            signals[rank] = has_signal(df_t, current_date)
        else:
            signals[rank] = False

    if signals.get(0, False):
        days_signal_top1 += 1
    else:
        if signals.get(1, False):
            days_signal_top2_not1 += 1
        elif signals.get(2, False):
            days_signal_top3_not12 += 1
        else:
            days_no_signal_any += 1

print(f"\n{'='*60}")
print(f"RESULTADOS ({total_scored_days} dias con score)")
print(f"{'='*60}")
print(f"Top 1 genera senal:              {days_signal_top1:>4d} ({days_signal_top1/total_scored_days*100:.1f}%)")
print(f"Top 1 NO, pero top 2 SI:         {days_signal_top2_not1:>4d} ({days_signal_top2_not1/total_scored_days*100:.1f}%)")
print(f"Top 1-2 NO, pero top 3 SI:       {days_signal_top3_not12:>4d} ({days_signal_top3_not12/total_scored_days*100:.1f}%)")
print(f"Ningun top 3 genera senal:        {days_no_signal_any:>4d} ({days_no_signal_any/total_scored_days*100:.1f}%)")
print(f"{'='*60}")
lost = days_signal_top2_not1 + days_signal_top3_not12
print(f"Senales perdidas (top 1 only):    {lost} ({lost/total_scored_days*100:.1f}%)")
