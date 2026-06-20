"""
================================================================================
ENGINE.PY — Motor de backtest (v3 — PRECOMPUTADO)
================================================================================
CAMBIOS vs v2:
  - Precomputa indicadores de los 50 tickers UNA SOLA VEZ al inicio
  - El bucle diario solo lee de memoria (dict de DataFrames)
  - ATR en 15 minutos, SMAs amplias
  - Velocidad: de ~4 min a ~10-20 segundos para 3 meses
================================================================================
"""

import duckdb
import pandas as pd
import numpy as np
from datetime import time, timedelta
from config import (
    DB_PATH, STRATEGY_DEFAULTS, TICKER_SCORE_WEIGHTS,
    MARKET_OPEN, MARKET_CLOSE, DB_TABLES, DB_COLUMNS,
)


# ==============================================================================
# CONEXIÓN A BASE DE DATOS
# ==============================================================================

def get_connection():
    return duckdb.connect(DB_PATH, read_only=True)

def get_available_tickers(con):
    result = con.execute(f"""
        SELECT DISTINCT {DB_COLUMNS['ticker']}
        FROM {DB_TABLES['prices_1min']}
        ORDER BY {DB_COLUMNS['ticker']}
    """).fetchall()
    return [row[0] for row in result]

def get_date_range(con):
    result = con.execute(f"""
        SELECT
            MIN(date_et),
            MAX(date_et)
        FROM {DB_TABLES['prices_1min']}
        WHERE date_et IS NOT NULL
    """).fetchone()
    return result[0], result[1]

def get_trading_days(con, start_date, end_date):
    result = con.execute(f"""
        SELECT DISTINCT date_et as trading_day
        FROM {DB_TABLES['prices_1min']}
        WHERE date_et >= ?
          AND date_et <= ?
          AND date_et IS NOT NULL
        ORDER BY trading_day
    """, [start_date, end_date]).fetchall()
    return [row[0] for row in result]

def get_ticker_pool(con):
    """Devuelve lista de tickers top 50 o fallback."""
    try:
        result = con.execute(f"""
            SELECT {DB_COLUMNS['ticker']}
            FROM {DB_TABLES['universe']}
            WHERE in_top50 = true
        """).fetchall()
        return [r[0] for r in result]
    except Exception:
        all_t = get_available_tickers(con)
        return all_t[:50]


# ==============================================================================
# CARGA DE DATOS
# ==============================================================================

def load_ticker_range(con, ticker, start_date, end_date):
    # time_min_et: 570 = 09:30 ET, 960 = 16:00 ET
    df = con.execute(f"""
        SELECT
            {DB_COLUMNS['timestamp']} as ts,
            {DB_COLUMNS['open']} as open,
            {DB_COLUMNS['high']} as high,
            {DB_COLUMNS['low']} as low,
            {DB_COLUMNS['close']} as close,
            {DB_COLUMNS['volume']} as volume,
            date_et,
            time_min_et
        FROM {DB_TABLES['prices_1min']}
        WHERE {DB_COLUMNS['ticker']} = ?
          AND date_et >= ?
          AND date_et <= ?
          AND time_min_et >= 570
          AND time_min_et < 960
        ORDER BY {DB_COLUMNS['timestamp']}
    """, [ticker, start_date, end_date]).fetchdf()
    return df

def load_ticker_day(con, ticker, date):
    return load_ticker_range(con, ticker, date, date)


# ==============================================================================
# INDICADORES
# ==============================================================================

def calculate_sma(series, period):
    return series.rolling(window=period, min_periods=period).mean()

def calculate_atr(high, low, close, period):
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(window=period, min_periods=period).mean()

def calculate_adx(high, low, close, period):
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

def resample_to_15min(df):
    df_r = df.copy()
    df_r['ts'] = pd.to_datetime(df_r['ts'])
    df_r = df_r.set_index('ts')
    resampled = df_r.resample('15min', label='left', closed='left').agg({
        'open': 'first', 'high': 'max', 'low': 'min',
        'close': 'last', 'volume': 'sum',
    }).dropna()
    return resampled.reset_index()

def add_indicators(df, params):
    """Calcula todos los indicadores sobre un DataFrame de 1 min."""
    df = df.copy()
    df['ts'] = pd.to_datetime(df['ts'])

    df['sma_fast'] = calculate_sma(df['close'], params['fast_period'])
    df['sma_slow'] = calculate_sma(df['close'], params['slow_period'])

    fast_above = (df['sma_fast'] > df['sma_slow']).fillna(False).astype(bool)
    fast_above_prev = fast_above.shift(1, fill_value=False)
    df['crossover'] = 0
    df.loc[fast_above & ~fast_above_prev, 'crossover'] = 1
    df.loc[~fast_above & fast_above_prev, 'crossover'] = -1

    df['vol_sma'] = calculate_sma(df['volume'].astype(float), params['vol_period'])
    df['adx'] = calculate_adx(df['high'], df['low'], df['close'], params['adx_period'])

    # ATR en 15 minutos
    df_15 = resample_to_15min(df[['ts', 'open', 'high', 'low', 'close', 'volume']])
    if len(df_15) >= params['atr_period'] + 1:
        df_15['atr_15m'] = calculate_atr(df_15['high'], df_15['low'], df_15['close'], params['atr_period'])
        df_15['ts_block'] = df_15['ts']
        df['ts_block'] = df['ts'].dt.floor('15min')
        atr_map = df_15[['ts_block', 'atr_15m']].dropna()
        df = df.merge(atr_map, on='ts_block', how='left')
        df['atr_15m'] = df['atr_15m'].ffill()
        df.drop(columns=['ts_block'], inplace=True)
    else:
        df['atr_15m'] = calculate_atr(df['high'], df['low'], df['close'], params['atr_period'])

    df['atr'] = df['atr_15m']
    df.drop(columns=['atr_15m'], inplace=True, errors='ignore')

    # Pullback detection
    # Condición: SMA fast > SMA slow (tendencia alcista)
    # + precio baja y toca SMA fast desde arriba
    # + luego rebota (cierre actual > SMA fast, cierre anterior <= SMA fast)
    in_uptrend = (df['sma_fast'] > df['sma_slow']).fillna(False).astype(bool)
    price_above_fast = df['close'] > df['sma_fast']
    price_was_at_fast = df['close'].shift(1) <= df['sma_fast'].shift(1)
    df['pullback'] = (in_uptrend & price_above_fast & price_was_at_fast).fillna(False).astype(int)

    # Columnas auxiliares — usar date_et y time_min_et (ET) en vez de ts (UTC)
    if 'date_et' in df.columns and 'time_min_et' in df.columns:
        df['bar_date'] = df['date_et'].apply(lambda d: d.date() if hasattr(d, 'date') else d)
        df['bar_time'] = df['time_min_et'].apply(
            lambda m: __import__('datetime').time(int(m) // 60, int(m) % 60) if pd.notna(m) else None
        )
    else:
        df['bar_date'] = df['ts'].dt.date
        df['bar_time'] = df['ts'].dt.time

    return df


# ==============================================================================
# PRECOMPUTACIÓN
# ==============================================================================

def precompute_all(con, tickers, start_date, end_date, params, progress_callback=None):
    """
    Carga y calcula indicadores de TODOS los tickers de una vez.
    Devuelve dict: {ticker: DataFrame con indicadores}
    """
    # Necesitamos lookback extra para que los indicadores estén listos
    # desde el primer día del periodo solicitado
    lookback_date = start_date - timedelta(days=20)

    ticker_data = {}
    total = len(tickers)

    for i, ticker in enumerate(tickers):
        if progress_callback:
            pct = int((i / total) * 30)  # Precomputación = 0-30% del progreso
            progress_callback(pct, f"Precomputando {ticker} ({i+1}/{total})")

        try:
            df = load_ticker_range(con, ticker, lookback_date, end_date)
            if len(df) < params['slow_period'] + 10:
                continue
            df = add_indicators(df, params)
            ticker_data[ticker] = df
        except Exception:
            continue

    return ticker_data


def _score_from_rows(rows_by_ticker):
    """
    Lógica interna de scoring: recibe dict {ticker: row} y devuelve
    (df_scores, best_ticker, best_score).
    """
    scores = []
    for ticker, last_row in rows_by_ticker.items():
        if pd.isna(last_row['adx']) or pd.isna(last_row['sma_fast']) or pd.isna(last_row['sma_slow']):
            continue

        adx_val = last_row['adx']
        vol_relative = last_row['volume'] / last_row['vol_sma'] if last_row['vol_sma'] > 0 else 0
        momentum = abs(last_row['sma_fast'] - last_row['sma_slow']) / last_row['close'] * 100

        scores.append({
            'ticker': ticker,
            'adx': adx_val,
            'vol_relative': vol_relative,
            'momentum': momentum,
        })

    if not scores:
        return pd.DataFrame(), None, None

    df_scores = pd.DataFrame(scores)

    for col in ['adx', 'vol_relative', 'momentum']:
        col_min = df_scores[col].min()
        col_max = df_scores[col].max()
        if col_max > col_min:
            df_scores[f'{col}_norm'] = (df_scores[col] - col_min) / (col_max - col_min)
        else:
            df_scores[f'{col}_norm'] = 0

    w = TICKER_SCORE_WEIGHTS
    df_scores['score'] = (
        df_scores['adx_norm'] * w['adx'] +
        df_scores['vol_relative_norm'] * w['volume_relative'] +
        df_scores['momentum_norm'] * w['momentum']
    )

    df_scores = df_scores.sort_values('score', ascending=False).reset_index(drop=True)
    best = df_scores.iloc[0]
    return df_scores, best['ticker'], round(best['score'], 4)


def compute_daily_scores(ticker_data, date, params):
    """
    Calcula scores de todos los tickers para un día dado,
    usando datos ya precomputados en memoria.
    NOTA: Usa la última barra del día actual (look-ahead si se llama al inicio del día).
    Mantener para compatibilidad. Usar compute_daily_scores_prev_day() para backtests.
    """
    rows = {}
    for ticker, df in ticker_data.items():
        day_data = df[df['bar_date'] == date]
        if day_data.empty:
            continue
        rows[ticker] = day_data.iloc[-1]

    return _score_from_rows(rows)


def compute_daily_scores_prev_day(ticker_data, date, trading_days, params):
    """
    Calcula scores usando datos del DÍA ANTERIOR (D-1).
    Elimina el look-ahead bias: la selección de ticker se basa en información
    disponible antes de la apertura del día actual.

    Args:
        ticker_data: dict {ticker: DataFrame} con indicadores precomputados
        date: fecha actual (se usarán datos del día anterior)
        trading_days: lista ordenada de días de trading
        params: parámetros de la estrategia

    Returns:
        (df_scores, best_ticker, best_score) — igual que compute_daily_scores
    """
    # Encontrar el día anterior en la lista de trading days
    try:
        idx = trading_days.index(date)
    except ValueError:
        return pd.DataFrame(), None, None

    if idx == 0:
        # Primer día: no hay día anterior, no podemos calcular score
        return pd.DataFrame(), None, None

    prev_date = trading_days[idx - 1]

    rows = {}
    for ticker, df in ticker_data.items():
        prev_data = df[df['bar_date'] == prev_date]
        if prev_data.empty:
            continue
        rows[ticker] = prev_data.iloc[-1]

    return _score_from_rows(rows)


# ==============================================================================
# TRADE CLASS
# ==============================================================================

class Trade:
    def __init__(self, ticker, entry_time, entry_price, shares, stop_loss, commission, slippage):
        self.ticker = ticker
        self.entry_time = entry_time
        self.entry_price = entry_price
        self.shares = shares
        self.stop_loss = stop_loss
        self.initial_stop = stop_loss
        self.commission_entry = commission
        self.slippage_entry = slippage
        self.exit_time = None
        self.exit_price = None
        self.commission_exit = 0
        self.slippage_exit = 0
        self.pnl_gross = 0
        self.pnl_net = 0
        self.exit_reason = None

    def close(self, exit_time, exit_price, commission, slippage, reason):
        self.exit_time = exit_time
        self.exit_price = exit_price
        self.commission_exit = commission
        self.slippage_exit = slippage
        self.exit_reason = reason
        self.pnl_gross = (self.exit_price - self.entry_price) * self.shares
        self.pnl_net = self.pnl_gross - self.commission_entry - self.commission_exit - self.slippage_entry - self.slippage_exit

    def to_dict(self):
        return {
            'ticker': self.ticker,
            'date': self.entry_time.date() if hasattr(self.entry_time, 'date') else self.entry_time,
            'entry_time': self.entry_time,
            'entry_price': round(self.entry_price, 4),
            'exit_time': self.exit_time,
            'exit_price': round(self.exit_price, 4) if self.exit_price else None,
            'shares': self.shares,
            'stop_loss': round(self.initial_stop, 4),
            'pnl_gross': round(self.pnl_gross, 2),
            'pnl_net': round(self.pnl_net, 2),
            'commission': round(self.commission_entry + self.commission_exit, 2),
            'slippage': round(self.slippage_entry + self.slippage_exit, 2),
            'exit_reason': self.exit_reason,
        }


# ==============================================================================
# MOTOR DE BACKTEST
# ==============================================================================

def run_backtest(params=None, start_date=None, end_date=None, progress_callback=None):
    p = {**STRATEGY_DEFAULTS}
    if params:
        p.update(params)

    con = get_connection()

    db_min, db_max = get_date_range(con)
    if start_date is None:
        start_date = db_min
    if end_date is None:
        end_date = db_max
    if isinstance(start_date, str):
        start_date = pd.to_datetime(start_date).date()
    if isinstance(end_date, str):
        end_date = pd.to_datetime(end_date).date()

    trading_days = get_trading_days(con, start_date, end_date)
    if not trading_days:
        con.close()
        return {'error': 'No hay días de trading en el rango seleccionado'}

    # ============================================================
    # PRECOMPUTACIÓN: cargar todos los tickers UNA VEZ
    # ============================================================
    ticker_pool = get_ticker_pool(con)

    if progress_callback:
        progress_callback(0, "Cargando y precomputando indicadores...")

    ticker_data = precompute_all(con, ticker_pool, start_date, end_date, p, progress_callback)

    con.close()

    if not ticker_data:
        return {'error': 'No se pudieron precomputar indicadores para ningún ticker'}

    # ============================================================
    # BUCLE PRINCIPAL (ahora solo lee de memoria)
    # ============================================================
    capital = float(p['initial_capital'])
    open_positions = []
    closed_trades = []
    daily_equity = []
    daily_tickers = []

    total_days = len(trading_days)
    force_close_time = time(15, 55)
    cutoff_time = time(14, 30)  # No abrir trades después de esta hora
    if 'cutoff_time' in p and p['cutoff_time']:
        parts = str(p['cutoff_time']).split(':')
        cutoff_time = time(int(parts[0]), int(parts[1]))

    for day_idx, current_date in enumerate(trading_days):

        if progress_callback:
            pct = 30 + int((day_idx / total_days) * 70)  # Backtest = 30-100%
            progress_callback(pct, f"Día {day_idx+1}/{total_days}: {current_date}")

        # PASO 1: Score de tickers usando datos del DÍA ANTERIOR (sin look-ahead)
        _, best_ticker, best_score = compute_daily_scores_prev_day(
            ticker_data, current_date, trading_days, p
        )

        if best_ticker is None:
            daily_equity.append({
                'date': current_date,
                'equity': capital + sum(t.shares * t.entry_price for t in open_positions),
            })
            daily_tickers.append({'date': current_date, 'ticker': None, 'score': None})
            continue

        daily_tickers.append({
            'date': current_date,
            'ticker': best_ticker,
            'score': best_score,
        })

        # PASO 2: Obtener datos del día (desde memoria)
        df = ticker_data.get(best_ticker)
        if df is None:
            daily_equity.append({'date': current_date, 'equity': capital})
            continue

        today_df = df[df['bar_date'] == current_date]
        if today_df.empty:
            daily_equity.append({'date': current_date, 'equity': capital})
            continue

        # PASO 3: Iterar barra por barra
        max_invested_today = 0  # Track máximo invertido durante el día

        for idx, row in today_df.iterrows():
            current_time = row['bar_time']
            current_price = row['close']

            # Track utilización intradía
            positions_value_now = sum(t.shares * t.entry_price for t in open_positions)
            total_equity_now = capital + positions_value_now
            if positions_value_now > max_invested_today:
                max_invested_today = positions_value_now

            # CIERRE FORZADO FIN DE DÍA
            if current_time >= force_close_time:
                for trade in open_positions[:]:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'fin_de_dia')
                    capital += (trade.exit_price * trade.shares) - comm - slip
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                continue

            # GESTIONAR POSICIONES ABIERTAS
            for trade in open_positions[:]:
                if trade.ticker != best_ticker:
                    continue

                atr_val = row['atr'] if not pd.isna(row['atr']) else 0
                if atr_val > 0:
                    new_stop = current_price - (atr_val * p['atr_multiplier'])
                    if new_stop > trade.stop_loss:
                        trade.stop_loss = new_stop

                if current_price <= trade.stop_loss:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'trailing_stop')
                    capital += (trade.exit_price * trade.shares) - comm - slip
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                    continue

                if row['crossover'] == -1:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'cruce_bajista')
                    capital += (trade.exit_price * trade.shares) - comm - slip
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                    continue

            # BUSCAR NUEVAS ENTRADAS
            if len(open_positions) >= p['max_positions']:
                continue

            # No abrir trades después del cutoff
            if current_time >= cutoff_time:
                continue

            if pd.isna(row['adx']) or pd.isna(row['atr']) or pd.isna(row['sma_fast']):
                continue

            # Señal de entrada: cruce alcista O pullback (si está activado)
            crossover_signal = (
                row['crossover'] == 1
                and row['volume'] > row['vol_sma'] * p['vol_multiplier']
                and row['adx'] > p['adx_threshold']
                and row['atr'] > 0
            )

            pullback_signal = (
                p.get('enable_pullback', False)
                and row.get('pullback', 0) == 1
                and row['adx'] > p['adx_threshold']
                and row['atr'] > 0
            )

            if crossover_signal or pullback_signal:

                stop_distance = row['atr'] * p['atr_multiplier']
                risk_amount = capital * p['risk_per_trade']
                shares = int(risk_amount / stop_distance)

                if shares <= 0:
                    continue

                entry_price = current_price
                comm = shares * p['commission_per_share']
                slip = shares * entry_price * p['slippage_pct']
                total_cost = (shares * entry_price) + comm + slip

                if total_cost > capital:
                    shares = int((capital * 0.95) / (entry_price + p['commission_per_share'] + entry_price * p['slippage_pct']))
                    if shares <= 0:
                        continue
                    comm = shares * p['commission_per_share']
                    slip = shares * entry_price * p['slippage_pct']
                    total_cost = (shares * entry_price) + comm + slip

                stop_loss = entry_price - stop_distance
                trade = Trade(
                    ticker=best_ticker,
                    entry_time=row['ts'],
                    entry_price=entry_price,
                    shares=shares,
                    stop_loss=stop_loss,
                    commission=comm,
                    slippage=slip,
                )
                capital -= total_cost
                open_positions.append(trade)

        # PASO 4: Equity del día + utilización de capital (máximo intradía)
        positions_value = sum(t.shares * t.entry_price for t in open_positions)
        total_equity = capital + positions_value
        # Usar el máximo invertido durante el día, no al cierre
        invested_pct = (max_invested_today / total_equity * 100) if total_equity > 0 else 0
        daily_equity.append({
            'date': current_date,
            'equity': total_equity,
            'invested_pct': round(invested_pct, 1),
            'invested_value': round(max_invested_today, 2),
            'cash': round(capital, 2),
        })

    # Cerrar pendientes
    for trade in open_positions[:]:
        trade.close(trade.entry_time, trade.entry_price, 0, 0, 'backtest_fin')
        closed_trades.append(trade)

    metrics = calculate_metrics(closed_trades, daily_equity, p)
    metrics['trades'] = [t.to_dict() for t in closed_trades]
    metrics['daily_equity'] = daily_equity
    metrics['daily_tickers'] = daily_tickers
    metrics['params'] = p
    metrics['start_date'] = str(start_date)
    metrics['end_date'] = str(end_date)

    if progress_callback:
        progress_callback(100, "Backtest completado")

    return metrics


# ==============================================================================
# MÉTRICAS
# ==============================================================================

def calculate_metrics(closed_trades, daily_equity, params):
    if not closed_trades:
        return {
            'total_trades': 0, 'winning_trades': 0, 'losing_trades': 0,
            'win_rate': 0, 'avg_win': 0, 'avg_loss': 0, 'profit_factor': 0,
            'total_pnl_net': 0, 'max_drawdown_pct': 0, 'sharpe_ratio': 0,
            'sortino_ratio': 0, 'final_capital': params['initial_capital'],
            'total_return_pct': 0, 'cagr_pct': 0,
        }

    pnls = [t.pnl_net for t in closed_trades]
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x <= 0]

    total_trades = len(closed_trades)
    winning_trades = len(wins)
    losing_trades = len(losses)
    win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
    avg_win = np.mean(wins) if wins else 0
    avg_loss = np.mean(losses) if losses else 0

    gross_wins = sum(wins) if wins else 0
    gross_losses = abs(sum(losses)) if losses else 0
    profit_factor = (gross_wins / gross_losses) if gross_losses > 0 else float('inf')
    total_pnl = sum(pnls)

    if daily_equity:
        equities = [e['equity'] for e in daily_equity]
        dates = [e['date'] for e in daily_equity]

        peak = equities[0]
        max_dd = 0
        for eq in equities:
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak * 100
            if dd > max_dd:
                max_dd = dd

        eq_series = pd.Series(equities)
        daily_returns = eq_series.pct_change().dropna()

        sharpe = (daily_returns.mean() / daily_returns.std() * np.sqrt(252)) if len(daily_returns) > 1 and daily_returns.std() > 0 else 0

        neg_returns = daily_returns[daily_returns < 0]
        sortino = (daily_returns.mean() / neg_returns.std() * np.sqrt(252)) if len(neg_returns) > 1 and neg_returns.std() > 0 else 0

        final_capital = equities[-1]
        total_return_pct = ((final_capital - params['initial_capital']) / params['initial_capital']) * 100

        if len(dates) > 1:
            years = (dates[-1] - dates[0]).days / 365.25
            cagr = ((final_capital / params['initial_capital']) ** (1 / years) - 1) * 100 if years > 0 and final_capital > 0 else 0
        else:
            cagr = 0

        # Capital utilization
        invested_pcts = [e.get('invested_pct', 0) for e in daily_equity]
        avg_utilization = np.mean(invested_pcts) if invested_pcts else 0
    else:
        max_dd = sharpe = sortino = cagr = 0
        final_capital = params['initial_capital'] + total_pnl
        total_return_pct = (total_pnl / params['initial_capital']) * 100
        avg_utilization = 0

    return {
        'total_trades': total_trades,
        'winning_trades': winning_trades,
        'losing_trades': losing_trades,
        'win_rate': round(win_rate, 2),
        'avg_win': round(avg_win, 2),
        'avg_loss': round(avg_loss, 2),
        'profit_factor': round(profit_factor, 2) if profit_factor != float('inf') else 999.99,
        'total_pnl_net': round(total_pnl, 2),
        'max_drawdown_pct': round(max_dd, 2),
        'sharpe_ratio': round(sharpe, 3),
        'sortino_ratio': round(sortino, 3),
        'final_capital': round(final_capital, 2),
        'total_return_pct': round(total_return_pct, 2),
        'cagr_pct': round(cagr, 2),
        'avg_capital_utilization': round(avg_utilization, 1),
    }


# ==============================================================================
# MOTOR DE BACKTEST MULTI-TICKER (v4)
# ==============================================================================

def run_backtest_multi(params=None, start_date=None, end_date=None,
                       num_tickers=3, progress_callback=None):
    """
    Backtest multi-ticker: monitoriza los top N tickers por día.
    Riesgo por trade proporcional al score de cada ticker.

    Args:
        num_tickers: cuántos tickers monitorizar por día (top N por score)
    """
    p = {**STRATEGY_DEFAULTS}
    if params:
        p.update(params)

    con = get_connection()

    db_min, db_max = get_date_range(con)
    if start_date is None:
        start_date = db_min
    if end_date is None:
        end_date = db_max
    if isinstance(start_date, str):
        start_date = pd.to_datetime(start_date).date()
    if isinstance(end_date, str):
        end_date = pd.to_datetime(end_date).date()

    trading_days = get_trading_days(con, start_date, end_date)
    if not trading_days:
        con.close()
        return {'error': 'No hay días de trading en el rango seleccionado'}

    # PRECOMPUTACIÓN
    ticker_pool = get_ticker_pool(con)

    if progress_callback:
        progress_callback(0, "Cargando y precomputando indicadores...")

    ticker_data = precompute_all(con, ticker_pool, start_date, end_date, p, progress_callback)
    con.close()

    if not ticker_data:
        return {'error': 'No se pudieron precomputar indicadores para ningún ticker'}

    # ESTADO
    capital = float(p['initial_capital'])
    open_positions = []
    closed_trades = []
    daily_equity = []
    daily_tickers = []

    total_days = len(trading_days)
    force_close_time = time(15, 55)
    cutoff_time = time(14, 30)
    if 'cutoff_time' in p and p['cutoff_time']:
        parts = str(p['cutoff_time']).split(':')
        cutoff_time = time(int(parts[0]), int(parts[1]))

    for day_idx, current_date in enumerate(trading_days):

        if progress_callback:
            pct = 30 + int((day_idx / total_days) * 70)
            progress_callback(pct, f"Día {day_idx+1}/{total_days}: {current_date}")

        # PASO 1: Top N tickers por score usando datos del DÍA ANTERIOR (sin look-ahead)
        scores_df, _, _ = compute_daily_scores_prev_day(
            ticker_data, current_date, trading_days, p
        )

        if scores_df is None or scores_df.empty:
            daily_equity.append({
                'date': current_date,
                'equity': capital + sum(t.shares * t.entry_price for t in open_positions),
            })
            daily_tickers.append({'date': current_date, 'ticker': None, 'score': None})
            continue

        top_n = scores_df.head(num_tickers)
        daily_tickers.append({
            'date': current_date,
            'ticker': ', '.join(top_n['ticker'].tolist()),
            'score': round(top_n['score'].iloc[0], 4),
        })

        # Calcular pesos de riesgo proporcionales al score
        total_score = top_n['score'].sum()
        if total_score <= 0:
            continue

        ticker_weights = {}
        for _, ticker_row in top_n.iterrows():
            weight = ticker_row['score'] / total_score
            ticker_weights[ticker_row['ticker']] = weight

        # PASO 2: Iterar por cada ticker del top N
        # Necesitamos sincronizar barras de múltiples tickers por timestamp
        # Recopilamos todas las barras del día de todos los top tickers
        all_bars = []
        for ticker in ticker_weights:
            df = ticker_data.get(ticker)
            if df is None:
                continue
            today = df[df['bar_date'] == current_date].copy()
            if today.empty:
                continue
            today = today.copy()
            today['_ticker'] = ticker
            today['_weight'] = ticker_weights[ticker]
            all_bars.append(today)

        if not all_bars:
            daily_equity.append({'date': current_date, 'equity': capital})
            continue

        combined = pd.concat(all_bars).sort_values('ts')

        # PASO 3: Iterar barra por barra (todas las barras de todos los tickers, ordenadas por tiempo)
        max_invested_today = 0  # Track máximo invertido durante el día

        for idx, row in combined.iterrows():
            current_time = row['bar_time']
            current_price = row['close']
            bar_ticker = row['_ticker']
            bar_weight = row['_weight']

            # Track utilización intradía
            positions_value_now = sum(t.shares * t.entry_price for t in open_positions)
            if positions_value_now > max_invested_today:
                max_invested_today = positions_value_now

            # CIERRE FORZADO FIN DE DÍA
            if current_time >= force_close_time:
                for trade in open_positions[:]:
                    if trade.ticker != bar_ticker:
                        continue
                    # Necesitamos el precio actual de este ticker
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'fin_de_dia')
                    capital += (trade.exit_price * trade.shares) - comm - slip
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                continue

            # GESTIONAR POSICIONES del ticker actual
            for trade in open_positions[:]:
                if trade.ticker != bar_ticker:
                    continue

                atr_val = row['atr'] if not pd.isna(row['atr']) else 0
                if atr_val > 0:
                    new_stop = current_price - (atr_val * p['atr_multiplier'])
                    if new_stop > trade.stop_loss:
                        trade.stop_loss = new_stop

                if current_price <= trade.stop_loss:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'trailing_stop')
                    capital += (trade.exit_price * trade.shares) - comm - slip
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                    continue

                if row['crossover'] == -1:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'cruce_bajista')
                    capital += (trade.exit_price * trade.shares) - comm - slip
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                    continue

            # BUSCAR NUEVAS ENTRADAS
            if len(open_positions) >= p['max_positions']:
                continue

            # No abrir trades después del cutoff
            if current_time >= cutoff_time:
                continue

            # No abrir dos posiciones en el mismo ticker
            if any(t.ticker == bar_ticker for t in open_positions):
                continue

            if pd.isna(row['adx']) or pd.isna(row['atr']) or pd.isna(row['sma_fast']):
                continue

            # Señal de entrada: cruce alcista O pullback (si está activado)
            crossover_signal = (
                row['crossover'] == 1
                and row['volume'] > row['vol_sma'] * p['vol_multiplier']
                and row['adx'] > p['adx_threshold']
                and row['atr'] > 0
            )

            pullback_signal = (
                p.get('enable_pullback', False)
                and row.get('pullback', 0) == 1
                and row['adx'] > p['adx_threshold']
                and row['atr'] > 0
            )

            if crossover_signal or pullback_signal:

                # Riesgo proporcional al score (sin multiplicar por num_tickers)
                # Con 3 tickers y weights 0.5/0.3/0.2:
                #   Ticker A: 3% × 0.5 = 1.5% riesgo
                #   Ticker B: 3% × 0.3 = 0.9% riesgo
                #   Ticker C: 3% × 0.2 = 0.6% riesgo
                #   Total máximo: 3% del capital
                risk_pct = p['risk_per_trade'] * bar_weight
                stop_distance = row['atr'] * p['atr_multiplier']
                risk_amount = capital * risk_pct
                shares = int(risk_amount / stop_distance)

                if shares <= 0:
                    continue

                entry_price = current_price

                # Hard cap: ninguna posición puede superar el 30% del capital
                max_position_value = capital * 0.30
                max_shares_by_capital = int(max_position_value / entry_price)
                shares = min(shares, max_shares_by_capital)

                if shares <= 0:
                    continue

                comm = shares * p['commission_per_share']
                slip = shares * entry_price * p['slippage_pct']
                total_cost = (shares * entry_price) + comm + slip

                if total_cost > capital:
                    shares = int((capital * 0.95) / (entry_price + p['commission_per_share'] + entry_price * p['slippage_pct']))
                    if shares <= 0:
                        continue
                    comm = shares * p['commission_per_share']
                    slip = shares * entry_price * p['slippage_pct']
                    total_cost = (shares * entry_price) + comm + slip

                stop_loss = entry_price - stop_distance
                trade = Trade(
                    ticker=bar_ticker,
                    entry_time=row['ts'],
                    entry_price=entry_price,
                    shares=shares,
                    stop_loss=stop_loss,
                    commission=comm,
                    slippage=slip,
                )
                capital -= total_cost
                open_positions.append(trade)

        # Cerrar posiciones de tickers que ya no están en el top N al final del día
        # (el cierre forzado ya maneja esto, pero por seguridad)
        for trade in open_positions[:]:
            if trade.ticker not in ticker_weights:
                # Buscar último precio del ticker
                df_t = ticker_data.get(trade.ticker)
                if df_t is not None:
                    today_t = df_t[df_t['bar_date'] == current_date]
                    if not today_t.empty:
                        last_price = today_t.iloc[-1]['close']
                        comm = trade.shares * p['commission_per_share']
                        slip = trade.shares * last_price * p['slippage_pct']
                        trade.close(today_t.iloc[-1]['ts'], last_price, comm, slip, 'fin_de_dia')
                        capital += (trade.exit_price * trade.shares) - comm - slip
                        closed_trades.append(trade)
                        open_positions.remove(trade)

        # EQUITY + utilización de capital (máximo intradía)
        positions_value = sum(t.shares * t.entry_price for t in open_positions)
        total_equity = capital + positions_value
        invested_pct = (max_invested_today / total_equity * 100) if total_equity > 0 else 0
        daily_equity.append({
            'date': current_date,
            'equity': total_equity,
            'invested_pct': round(invested_pct, 1),
            'invested_value': round(max_invested_today, 2),
            'cash': round(capital, 2),
        })

    # Cerrar pendientes
    for trade in open_positions[:]:
        trade.close(trade.entry_time, trade.entry_price, 0, 0, 'backtest_fin')
        closed_trades.append(trade)

    metrics = calculate_metrics(closed_trades, daily_equity, p)
    metrics['trades'] = [t.to_dict() for t in closed_trades]
    metrics['daily_equity'] = daily_equity
    metrics['daily_tickers'] = daily_tickers
    metrics['params'] = p
    metrics['params']['num_tickers'] = num_tickers
    metrics['start_date'] = str(start_date)
    metrics['end_date'] = str(end_date)

    if progress_callback:
        progress_callback(100, "Backtest multi-ticker completado")

    return metrics


# ==============================================================================
# UTILIDADES DASHBOARD
# ==============================================================================

def get_monthly_pnl(trades):
    if not trades:
        return pd.DataFrame(columns=['year', 'month', 'pnl'])
    df = pd.DataFrame(trades)
    df['date'] = pd.to_datetime(df['date'])
    df['year'] = df['date'].dt.year
    df['month'] = df['date'].dt.month
    monthly = df.groupby(['year', 'month'])['pnl_net'].sum().reset_index()
    monthly.columns = ['year', 'month', 'pnl']
    return monthly

def get_preset_periods(con):
    db_min, db_max = get_date_range(con)
    periods = []

    periods.append({'label': 'Últimos 3 meses', 'start': db_max - timedelta(days=90), 'end': db_max})
    periods.append({'label': 'Últimos 6 meses', 'start': db_max - timedelta(days=180), 'end': db_max})

    for year in range(db_max.year, db_min.year - 1, -1):
        from datetime import date
        h1_s, h1_e = date(year, 1, 1), date(year, 6, 30)
        h2_s, h2_e = date(year, 7, 1), date(year, 12, 31)

        if h2_s <= db_max and h2_e >= db_min:
            periods.append({
                'label': f'{year} H2 (Jul-Dic)',
                'start': max(h2_s, db_min), 'end': min(h2_e, db_max),
            })
        if h1_s <= db_max and h1_e >= db_min:
            periods.append({
                'label': f'{year} H1 (Ene-Jun)',
                'start': max(h1_s, db_min), 'end': min(h1_e, db_max),
            })

    return periods
