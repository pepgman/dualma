"""
================================================================================
ENGINE_SPY.PY — SPY Enhanced v3 (SPY como base, momentum encima)
================================================================================
Lógica:
  - 100% del capital en SPY siempre
  - Cuando hay señal de momentum: vende la parte necesaria del SPY,
    opera el trade intradía, y al cerrar recompra SPY con los proceeds
  - Sin protección: nunca sale completamente del SPY
  
  Beneficio: capital siempre trabajando (SPY ~10% anual)
             + alpha del momentum cuando hay señales
================================================================================
"""

import pandas as pd
import numpy as np
from datetime import time, timedelta
from config import (
    DB_PATH, STRATEGY_DEFAULTS, TICKER_SCORE_WEIGHTS,
    MARKET_OPEN, MARKET_CLOSE, DB_TABLES, DB_COLUMNS,
)
from engine import (
    get_connection, get_date_range, get_trading_days, get_ticker_pool,
    load_ticker_range, add_indicators, precompute_all,
    compute_daily_scores, compute_daily_scores_prev_day, Trade,
    get_monthly_pnl, get_preset_periods,
)


# ==============================================================================
# DATOS SPY
# ==============================================================================

def load_spy_daily(con, start_date, end_date):
    lookback = start_date - timedelta(days=400)
    df = con.execute(f"""
        SELECT
            {DB_COLUMNS['date']} as date,
            {DB_COLUMNS['close']} as close
        FROM {DB_TABLES['prices_daily']}
        WHERE {DB_COLUMNS['ticker']} = 'SPY'
          AND {DB_COLUMNS['date']} >= ?
          AND {DB_COLUMNS['date']} <= ?
        ORDER BY {DB_COLUMNS['date']}
    """, [lookback, end_date]).fetchdf()
    return df


def build_spy_price_map(spy_daily):
    price_map = {}
    for _, row in spy_daily.iterrows():
        d = row['date']
        if hasattr(d, 'date'):
            d = d.date()
        price_map[d] = row['close']
    return price_map


# ==============================================================================
# MOTOR SPY ENHANCED v3
# ==============================================================================

def run_backtest_spy_enhanced(params=None, start_date=None, end_date=None,
                               num_tickers=3, spy_fast=50, spy_slow=200,
                               spy_allocation=0.9,
                               progress_callback=None):
    """
    100% en SPY siempre. Momentum opera encima vendiendo/recomprando SPY.
    spy_fast, spy_slow, spy_allocation: parámetros de protección.
    Si enable_protection=True en params, usa SMAs diarias para salir/entrar del SPY.
    """
    p = {**STRATEGY_DEFAULTS}
    if params:
        p.update(params)

    enable_protection = p.get('enable_protection', False)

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

    # Cargar precios diarios del SPY
    if progress_callback:
        progress_callback(0, "Cargando datos SPY...")

    spy_daily = load_spy_daily(con, start_date, end_date)
    spy_price_map = build_spy_price_map(spy_daily)
    sorted_spy_dates = sorted(spy_price_map.keys())

    def get_spy_price(date):
        if date in spy_price_map:
            return spy_price_map[date]
        prior = [d for d in sorted_spy_dates if d <= date]
        return spy_price_map[prior[-1]] if prior else None

    # Calcular señales de protección (si está activada)
    protection_map = {}
    if enable_protection:
        df_prot = spy_daily.copy()
        df_prot['date_clean'] = df_prot['date'].apply(lambda d: d.date() if hasattr(d, 'date') else d)
        df_prot['sma_fast'] = df_prot['close'].rolling(window=spy_fast, min_periods=spy_fast).mean()
        df_prot['sma_slow'] = df_prot['close'].rolling(window=spy_slow, min_periods=spy_slow).mean()
        for _, row in df_prot.iterrows():
            if not pd.isna(row['sma_slow']):
                protection_map[row['date_clean']] = 1 if row['sma_fast'] > row['sma_slow'] else 0

    def should_be_in_spy(date):
        """Devuelve True si debemos estar en SPY (basado en señal del día anterior)."""
        if not enable_protection:
            return True  # Sin protección = siempre en SPY
        prior = [d for d in protection_map.keys() if d < date]
        if prior:
            return protection_map[max(prior)] == 1
        return True  # Default: en SPY

    # Precomputar momentum
    if progress_callback:
        progress_callback(5, "Precomputando indicadores momentum...")

    ticker_pool = get_ticker_pool(con)
    ticker_data = precompute_all(con, ticker_pool, start_date, end_date, p, progress_callback)
    con.close()

    if not ticker_data:
        return {'error': 'No se pudieron precomputar indicadores'}

    # ==================================================================
    # ESTADO INICIAL
    # ==================================================================
    total_capital = float(p['initial_capital'])
    first_spy_price = get_spy_price(trading_days[0])
    if not first_spy_price:
        return {'error': 'No hay precio de SPY para la fecha inicial'}

    # Solo comprar SPY si la protección lo permite
    if should_be_in_spy(trading_days[0]):
        spy_shares = int(total_capital / first_spy_price)
        cash = total_capital - spy_shares * first_spy_price
        in_spy = True
    else:
        spy_shares = 0
        cash = total_capital
        in_spy = False

    open_positions = []
    closed_trades = []
    daily_equity = []
    daily_tickers = []

    total_days = len(trading_days)
    force_close_time = time(15, 55)
    cutoff_time = time(14, 30)  # No abrir trades nuevos después de esta hora
    if 'cutoff_time' in p and p['cutoff_time']:
        parts = str(p['cutoff_time']).split(':')
        cutoff_time = time(int(parts[0]), int(parts[1]))

    for day_idx, current_date in enumerate(trading_days):

        if progress_callback:
            pct = 30 + int((day_idx / total_days) * 70)
            progress_callback(pct, f"Día {day_idx+1}/{total_days}: {current_date}")

        spy_price = get_spy_price(current_date)
        if not spy_price:
            spy_val = spy_shares * (get_spy_price(trading_days[max(0, day_idx-1)]) or 0)
            daily_equity.append({
                'date': current_date,
                'equity': cash + spy_val,
                'in_spy': in_spy,
            })
            daily_tickers.append({'date': current_date, 'ticker': 'SPY (hold)' if in_spy else 'CASH', 'score': None})
            continue

        # PROTECCIÓN: entrar o salir del SPY según señal
        want_spy = should_be_in_spy(current_date)

        if want_spy and not in_spy and spy_price > 0:
            # Entrar en SPY
            spy_shares = int(cash / spy_price)
            cash -= spy_shares * spy_price
            in_spy = True

        elif not want_spy and in_spy and spy_price > 0:
            # Salir del SPY
            cash += spy_shares * spy_price
            spy_shares = 0
            in_spy = False

        # Scoring usando datos del DÍA ANTERIOR (sin look-ahead bias)
        df_scores, best_ticker, best_score = compute_daily_scores_prev_day(
            ticker_data, current_date, trading_days, p
        )

        if best_ticker is None:
            spy_val = spy_shares * spy_price
            daily_equity.append({
                'date': current_date,
                'equity': cash + spy_val,
                'in_spy': in_spy,
            })
            daily_tickers.append({'date': current_date, 'ticker': 'SPY (hold)' if in_spy else 'CASH', 'score': None})
            continue

        # Top N tickers para hoy
        top_n = df_scores.head(num_tickers)['ticker'].tolist()
        daily_tickers.append({'date': current_date, 'ticker': ','.join(top_n), 'score': best_score})

        # Construir DataFrame combinado de todos los top N tickers, ordenado por timestamp
        frames = []
        for ticker in top_n:
            df_t = ticker_data.get(ticker)
            if df_t is None:
                continue
            today_t = df_t[df_t['bar_date'] == current_date].copy()
            if today_t.empty:
                continue
            today_t['_ticker'] = ticker
            frames.append(today_t)

        if not frames:
            spy_val = spy_shares * spy_price
            daily_equity.append({'date': current_date, 'equity': cash + spy_val, 'in_spy': in_spy})
            continue

        combined_df = pd.concat(frames).sort_values('ts').reset_index(drop=True)

        # ==============================================================
        # Iterar barra por barra (todos los top N tickers intercalados)
        # ==============================================================
        for idx, row in combined_df.iterrows():
            current_time = row['bar_time']
            current_price = row['close']
            bar_ticker = row['_ticker']

            # CIERRE FORZADO FIN DE DÍA
            if current_time >= force_close_time:
                for trade in open_positions[:]:
                    if trade.ticker != bar_ticker:
                        continue
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'fin_de_dia')
                    proceeds = (trade.exit_price * trade.shares) - comm - slip
                    if in_spy and spy_price > 0:
                        new_spy = int(proceeds / spy_price)
                        spy_shares += new_spy
                        cash += proceeds - (new_spy * spy_price)
                    else:
                        cash += proceeds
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
                    proceeds = (trade.exit_price * trade.shares) - comm - slip
                    if in_spy and spy_price > 0:
                        new_spy = int(proceeds / spy_price)
                        spy_shares += new_spy
                        cash += proceeds - (new_spy * spy_price)
                    else:
                        cash += proceeds
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                    continue

                if row['crossover'] == -1:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(row['ts'], current_price, comm, slip, 'cruce_bajista')
                    proceeds = (trade.exit_price * trade.shares) - comm - slip
                    if in_spy and spy_price > 0:
                        new_spy = int(proceeds / spy_price)
                        spy_shares += new_spy
                        cash += proceeds - (new_spy * spy_price)
                    else:
                        cash += proceeds
                    closed_trades.append(trade)
                    open_positions.remove(trade)
                    continue

            # NUEVAS ENTRADAS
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
                # Calcular tamaño basado en valor total del portfolio
                total_value = cash + spy_shares * spy_price
                stop_distance = row['atr'] * p['atr_multiplier']
                risk_amount = total_value * p['risk_per_trade']
                shares = int(risk_amount / stop_distance)

                if shares <= 0:
                    continue

                entry_price = current_price
                max_shares = int((total_value * 0.30) / entry_price)
                shares = min(shares, max_shares)

                if shares <= 0:
                    continue

                comm = shares * p['commission_per_share']
                slip = shares * entry_price * p['slippage_pct']
                total_cost = (shares * entry_price) + comm + slip

                # Vender SPY para financiar el trade
                available_cash = cash
                if total_cost > available_cash and spy_shares > 0 and spy_price > 0:
                    spy_to_sell = min(
                        int((total_cost - available_cash) / spy_price) + 1,
                        spy_shares
                    )
                    cash += spy_to_sell * spy_price
                    spy_shares -= spy_to_sell
                    available_cash = cash

                if total_cost > available_cash:
                    shares = int((available_cash * 0.95) / (entry_price + p['commission_per_share'] + entry_price * p['slippage_pct']))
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
                cash -= total_cost
                open_positions.append(trade)

        # CIERRE FORZADO: cerrar TODAS las posiciones que queden abiertas al final del día
        # Esto incluye posiciones de tickers que no son el best_ticker de hoy
        for trade in open_positions[:]:
            # Buscar último precio del día para el ticker de esta posición
            df_trade_ticker = ticker_data.get(trade.ticker)
            if df_trade_ticker is not None:
                today_trade = df_trade_ticker[df_trade_ticker['bar_date'] == current_date]
                if not today_trade.empty:
                    last_row = today_trade.iloc[-1]
                    close_price = last_row['close']
                    close_ts = last_row['ts']
                else:
                    # No hay datos hoy para este ticker — usar precio de entrada
                    close_price = trade.entry_price
                    close_ts = trade.entry_time
            else:
                close_price = trade.entry_price
                close_ts = trade.entry_time

            comm = trade.shares * p['commission_per_share']
            slip = trade.shares * close_price * p['slippage_pct']
            trade.close(close_ts, close_price, comm, slip, 'fin_de_dia')
            proceeds = (trade.exit_price * trade.shares) - comm - slip
            if in_spy and spy_price > 0:
                new_spy = int(proceeds / spy_price)
                spy_shares += new_spy
                cash += proceeds - (new_spy * spy_price)
            else:
                cash += proceeds
            closed_trades.append(trade)
            open_positions.remove(trade)

        # EQUITY del día
        spy_val = spy_shares * spy_price
        mom_val = sum(t.shares * t.entry_price for t in open_positions)
        total_eq = cash + spy_val + mom_val
        daily_equity.append({
            'date': current_date,
            'equity': total_eq,
            'in_spy': in_spy,
        })

    # Cerrar pendientes
    for trade in open_positions[:]:
        trade.close(trade.entry_time, trade.entry_price, 0, 0, 'backtest_fin')
        closed_trades.append(trade)

    # ==================================================================
    # MÉTRICAS
    # ==================================================================
    last_spy_price = get_spy_price(trading_days[-1]) or first_spy_price
    final_spy_val = spy_shares * last_spy_price
    final_equity = cash + final_spy_val

    total_return = ((final_equity - total_capital) / total_capital) * 100

    equities = [e['equity'] for e in daily_equity]
    peak = equities[0]
    max_dd = 0
    for eq in equities:
        if eq > peak:
            peak = eq
        if peak > 0:
            dd = (peak - eq) / peak * 100
            if dd > max_dd:
                max_dd = dd

    eq_series = pd.Series(equities)
    daily_returns = eq_series.pct_change().dropna()
    sharpe = (daily_returns.mean() / daily_returns.std() * np.sqrt(252)) if len(daily_returns) > 1 and daily_returns.std() > 0 else 0

    years = (trading_days[-1] - trading_days[0]).days / 365.25
    cagr = ((final_equity / total_capital) ** (1 / years) - 1) * 100 if years > 0 and final_equity > 0 else 0

    pnls = [t.pnl_net for t in closed_trades]
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x <= 0]
    total_trades = len(closed_trades)

    # Buy-and-hold SPY
    bh_end = get_spy_price(trading_days[-1])
    spy_buyhold_return = round(((bh_end / first_spy_price) - 1) * 100, 2) if bh_end else None

    bh_shares = int(total_capital / first_spy_price)
    bh_cash = total_capital - bh_shares * first_spy_price
    spy_buyhold_equity = []
    last_price = first_spy_price
    for td in trading_days:
        p_td = spy_price_map.get(td, None)
        if p_td:
            last_price = p_td
        spy_buyhold_equity.append({'date': td, 'equity': bh_cash + bh_shares * last_price})

    gross_wins = sum(wins) if wins else 0
    gross_losses = abs(sum(losses)) if losses else 0

    metrics = {
        'total_trades': total_trades,
        'winning_trades': len(wins),
        'losing_trades': len(losses),
        'win_rate': round((len(wins) / total_trades * 100) if total_trades > 0 else 0, 2),
        'avg_win': round(np.mean(wins), 2) if wins else 0,
        'avg_loss': round(np.mean(losses), 2) if losses else 0,
        'profit_factor': round(gross_wins / gross_losses, 2) if gross_losses > 0 else 0,
        'total_pnl_net': round(sum(pnls), 2) if pnls else 0,
        'max_drawdown_pct': round(max_dd, 2),
        'sharpe_ratio': round(sharpe, 3),
        'sortino_ratio': 0,
        'final_capital': round(final_equity, 2),
        'total_return_pct': round(total_return, 2),
        'cagr_pct': round(cagr, 2),
        'avg_capital_utilization': 100.0,
        'trades': [t.to_dict() for t in closed_trades],
        'daily_equity': daily_equity,
        'daily_tickers': daily_tickers,
        'spy_buyhold_equity': spy_buyhold_equity,
        'spy_buyhold_return': spy_buyhold_return,
        'days_in_spy': sum(1 for e in daily_equity if e.get('in_spy', False)),
        'days_in_cash': sum(1 for e in daily_equity if not e.get('in_spy', False)),
        'spy_pct': round(sum(1 for e in daily_equity if e.get('in_spy', False)) / len(daily_equity) * 100, 1) if daily_equity else 0,
        'params': {**p, 'num_tickers': num_tickers, 'spy_fast_sma': spy_fast, 'spy_slow_sma': spy_slow, 'enable_protection': enable_protection},
        'start_date': str(start_date),
        'end_date': str(end_date),
    }

    if progress_callback:
        progress_callback(100, "SPY Enhanced completado")

    return metrics
