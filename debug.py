from datetime import date, timedelta
from engine import get_connection, get_ticker_pool, load_ticker_range, add_indicators

params = {
    'fast_period': 60, 'slow_period': 195, 'atr_multiplier': 2.5,
    'adx_threshold': 20, 'vol_multiplier': 1.2, 'vol_period': 20,
    'atr_period': 14,
}

start = date(2025, 3, 27)
end = date(2026, 3, 27)
lookback = start - timedelta(days=20)

con = get_connection()
pool = get_ticker_pool(con)

for ticker in pool[:3]:
    print(f"\n{ticker}:")
    try:
        df = load_ticker_range(con, ticker, lookback, end)
        print(f"  Barras: {len(df)} (need {params['slow_period'] + 10})")
        if len(df) < params['slow_period'] + 10:
            print(f"  SKIPPED: not enough bars")
            continue
        df = add_indicators(df, params)
        print(f"  Indicators OK, cols: {list(df.columns)}")
    except Exception as e:
        print(f"  ERROR: {e}")
        import traceback
        traceback.print_exc()

con.close()
