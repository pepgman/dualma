"""
================================================================================
ENGINE_SCAN.PY — Estrategia A: Escaneo Intradía de 50 Tickers
================================================================================
Lógica:
  - 100% del capital en SPY siempre (base)
  - Monitoriza los 50 tickers del universo barra por barra
  - Cuando CUALQUIER ticker produce señal de crossover con confirmación,
    abre trade (vende SPY parcial, compra ticker)
  - NO hay scoring previo ni selección de ticker anticipada
  - La señal ES la selección
  - Sin look-ahead posible: cada decisión usa solo datos hasta ese instante

Diferencias vs engine_spy.py original:
  - No hay compute_daily_scores() — no se elige ticker por anticipado
  - Se iteran TODOS los tickers simultáneamente, ordenados por timestamp
  - Múltiples tickers pueden dar señal el mismo día
  - Max 3 posiciones simultáneas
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
    Trade, calculate_metrics,
    get_monthly_pnl, get_preset_periods,
)
from engine_spy import load_spy_daily, build_spy_price_map


# ==============================================================================
# DEFAULTS ESPECÍFICOS DE ESTA ESTRATEGIA
# ==============================================================================

SCAN_DEFAULTS = {
    **STRATEGY_DEFAULTS,
    "fast_period": 90,
    "slow_period": 300,
    "risk_per_trade": 0.03,
    "max_positions": 3,
    "atr_multiplier": 2.5,
    "adx_threshold": 20,
    "vol_multiplier": 1.2,
    "enable_protection": False,
    "enable_pullback": False,
}


# ==============================================================================
# MOTOR DE BACKTEST — ESCANEO DE 50 TICKERS
# ==============================================================================

def run_backtest_scan(params=None, start_date=None, end_date=None,
                      spy_fast=50, spy_slow=200,
                      progress_callback=None):
    """
    Backtest intradía escaneando todos los tickers simultáneamente.
    Sin scoring previo — la señal es la selección.
    """
    p = {**SCAN_DEFAULTS}
    if params:
        p.update(params)

    enable_protection = p.get('enable_protection', False)
    max_positions = p.get('max_positions', 3)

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

    # ------------------------------------------------------------------
    # CARGAR DATOS SPY (diarios, para protección y precio de referencia)
    # ------------------------------------------------------------------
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

    # ------------------------------------------------------------------
    # PROTECCIÓN SPY (opcional)
    # ------------------------------------------------------------------
    protection_map = {}
    if enable_protection:
        df_prot = spy_daily.copy()
        df_prot['date_clean'] = df_prot['date'].apply(
            lambda d: d.date() if hasattr(d, 'date') else d
        )
        df_prot['sma_fast'] = df_prot['close'].rolling(
            window=spy_fast, min_periods=spy_fast
        ).mean()
        df_prot['sma_slow'] = df_prot['close'].rolling(
            window=spy_slow, min_periods=spy_slow
        ).mean()
        for _, row in df_prot.iterrows():
            if not pd.isna(row['sma_slow']):
                protection_map[row['date_clean']] = (
                    1 if row['sma_fast'] > row['sma_slow'] else 0
                )

    def should_be_in_spy(date):
        if not enable_protection:
            return True
        prior = [d for d in protection_map.keys() if d < date]
        if prior:
            return protection_map[max(prior)] == 1
        return True

    # ------------------------------------------------------------------
    # PRECOMPUTAR INDICADORES DE TODOS LOS TICKERS
    # ------------------------------------------------------------------
    if progress_callback:
        progress_callback(5, "Precomputando indicadores de 50 tickers...")

    ticker_pool = get_ticker_pool(con)
    ticker_data = precompute_all(
        con, ticker_pool, start_date, end_date, p, progress_callback
    )
    con.close()

    if not ticker_data:
        return {'error': 'No se pudieron precomputar indicadores'}

    # ------------------------------------------------------------------
    # ESTADO INICIAL
    # ------------------------------------------------------------------
    total_capital = float(p['initial_capital'])
    first_spy_price = get_spy_price(trading_days[0])
    if not first_spy_price:
        return {'error': 'No hay precio de SPY para la fecha inicial'}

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
    daily_signals = []  # Para tracking de señales por día

    total_days = len(trading_days)
    force_close_time = time(15, 55)
    cutoff_time = time(14, 30)
    if 'cutoff_time' in p and p['cutoff_time']:
        parts = str(p['cutoff_time']).split(':')
        cutoff_time = time(int(parts[0]), int(parts[1]))

    # ------------------------------------------------------------------
    # BUCLE PRINCIPAL — DÍA POR DÍA
    # ------------------------------------------------------------------
    for day_idx, current_date in enumerate(trading_days):

        if progress_callback:
            pct = 30 + int((day_idx / total_days) * 70)
            progress_callback(pct, f"Día {day_idx+1}/{total_days}: {current_date}")

        spy_price = get_spy_price(current_date)
        if not spy_price:
            spy_val = spy_shares * (
                get_spy_price(trading_days[max(0, day_idx - 1)]) or 0
            )
            daily_equity.append({
                'date': current_date,
                'equity': cash + spy_val,
                'in_spy': in_spy,
            })
            continue

        # PROTECCIÓN: entrar o salir del SPY
        want_spy = should_be_in_spy(current_date)

        if want_spy and not in_spy and spy_price > 0:
            spy_shares = int(cash / spy_price)
            cash -= spy_shares * spy_price
            in_spy = True
        elif not want_spy and in_spy and spy_price > 0:
            cash += spy_shares * spy_price
            spy_shares = 0
            in_spy = False

        # ==============================================================
        # CONSTRUIR TIMELINE COMBINADO DEL DÍA
        # Todas las barras de todos los tickers, ordenadas por tiempo
        # ==============================================================
        all_bars = []
        for ticker, df in ticker_data.items():
            today = df[df['bar_date'] == current_date]
            if today.empty:
                continue
            today_copy = today.copy()
            today_copy['_ticker'] = ticker
            all_bars.append(today_copy)

        if not all_bars:
            spy_val = spy_shares * spy_price
            daily_equity.append({
                'date': current_date,
                'equity': cash + spy_val,
                'in_spy': in_spy,
            })
            continue

        combined = pd.concat(all_bars).sort_values('ts')

        signals_today = 0
        trades_opened_today = []

        # ==============================================================
        # ITERAR BARRA POR BARRA (todos los tickers mezclados)
        # ==============================================================
        for idx, row in combined.iterrows():
            current_time = row['bar_time']
            current_price = row['close']
            bar_ticker = row['_ticker']

            # ----------------------------------------------------------
            # CIERRE FORZADO FIN DE DÍA
            # ----------------------------------------------------------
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

            # ----------------------------------------------------------
            # GESTIONAR POSICIONES ABIERTAS DEL TICKER ACTUAL
            # ----------------------------------------------------------
            for trade in open_positions[:]:
                if trade.ticker != bar_ticker:
                    continue

                # Actualizar trailing stop
                atr_val = row['atr'] if not pd.isna(row['atr']) else 0
                if atr_val > 0:
                    new_stop = current_price - (atr_val * p['atr_multiplier'])
                    if new_stop > trade.stop_loss:
                        trade.stop_loss = new_stop

                # Trailing stop hit
                if current_price <= trade.stop_loss:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(
                        row['ts'], current_price, comm, slip, 'trailing_stop'
                    )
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

                # Cruce bajista
                if row['crossover'] == -1:
                    comm = trade.shares * p['commission_per_share']
                    slip = trade.shares * current_price * p['slippage_pct']
                    trade.close(
                        row['ts'], current_price, comm, slip, 'cruce_bajista'
                    )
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

            # ----------------------------------------------------------
            # BUSCAR NUEVAS ENTRADAS
            # ----------------------------------------------------------

            # Límite de posiciones
            if len(open_positions) >= max_positions:
                continue

            # Cutoff horario
            if current_time >= cutoff_time:
                continue

            # No abrir dos posiciones en el mismo ticker
            if any(t.ticker == bar_ticker for t in open_positions):
                continue

            # Indicadores válidos
            if (pd.isna(row['adx']) or pd.isna(row['atr'])
                    or pd.isna(row['sma_fast'])):
                continue

            # ----------------------------------------------------------
            # SEÑAL DE ENTRADA
            # ----------------------------------------------------------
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

            if not (crossover_signal or pullback_signal):
                continue

            signals_today += 1

            # ----------------------------------------------------------
            # POSITION SIZING
            # ----------------------------------------------------------
            total_value = cash + spy_shares * spy_price
            # Incluir valor de posiciones abiertas
            for t in open_positions:
                total_value += t.shares * t.entry_price

            stop_distance = row['atr'] * p['atr_multiplier']
            risk_amount = total_value * p['risk_per_trade']
            shares = int(risk_amount / stop_distance)

            if shares <= 0:
                continue

            entry_price = current_price

            # Hard cap: 30% del capital por posición
            max_shares = int((total_value * 0.30) / entry_price)
            shares = min(shares, max_shares)

            if shares <= 0:
                continue

            comm = shares * p['commission_per_share']
            slip = shares * entry_price * p['slippage_pct']
            total_cost = (shares * entry_price) + comm + slip

            # Vender SPY para financiar si no hay cash suficiente
            available_cash = cash
            if total_cost > available_cash and spy_shares > 0 and spy_price > 0:
                spy_to_sell = min(
                    int((total_cost - available_cash) / spy_price) + 1,
                    spy_shares
                )
                cash += spy_to_sell * spy_price
                spy_shares -= spy_to_sell
                available_cash = cash

            # Si aún no alcanza, reducir tamaño
            if total_cost > available_cash:
                shares = int(
                    (available_cash * 0.95) /
                    (entry_price + p['commission_per_share']
                     + entry_price * p['slippage_pct'])
                )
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
            trades_opened_today.append(bar_ticker)

        # ==============================================================
        # EQUITY DEL DÍA
        # ==============================================================
        spy_val = spy_shares * spy_price
        # Valorar posiciones momentum al último precio conocido
        mom_val = 0
        for trade in open_positions:
            # Buscar último precio del ticker en las barras de hoy
            ticker_bars = combined[combined['_ticker'] == trade.ticker]
            if not ticker_bars.empty:
                mom_val += trade.shares * ticker_bars.iloc[-1]['close']
            else:
                mom_val += trade.shares * trade.entry_price

        total_eq = cash + spy_val + mom_val
        daily_equity.append({
            'date': current_date,
            'equity': total_eq,
            'in_spy': in_spy,
            'signals': signals_today,
            'positions': len(open_positions),
            'trades_opened': trades_opened_today[:],
        })

    # ------------------------------------------------------------------
    # CERRAR POSICIONES PENDIENTES AL FINAL DEL BACKTEST
    # ------------------------------------------------------------------
    for trade in open_positions[:]:
        trade.close(trade.entry_time, trade.entry_price, 0, 0, 'backtest_fin')
        closed_trades.append(trade)

    # ------------------------------------------------------------------
    # MÉTRICAS
    # ------------------------------------------------------------------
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
    sharpe = (
        (daily_returns.mean() / daily_returns.std() * np.sqrt(252))
        if len(daily_returns) > 1 and daily_returns.std() > 0
        else 0
    )

    years = (trading_days[-1] - trading_days[0]).days / 365.25
    cagr = (
        ((final_equity / total_capital) ** (1 / years) - 1) * 100
        if years > 0 and final_equity > 0
        else 0
    )

    pnls = [t.pnl_net for t in closed_trades]
    wins = [x for x in pnls if x > 0]
    losses = [x for x in pnls if x <= 0]
    total_trades = len(closed_trades)

    gross_wins = sum(wins) if wins else 0
    gross_losses = abs(sum(losses)) if losses else 0

    # Buy & Hold SPY
    bh_end = get_spy_price(trading_days[-1])
    spy_buyhold_return = (
        round(((bh_end / first_spy_price) - 1) * 100, 2)
        if bh_end else None
    )

    bh_shares = int(total_capital / first_spy_price)
    bh_cash = total_capital - bh_shares * first_spy_price
    spy_buyhold_equity = []
    last_price = first_spy_price
    for td in trading_days:
        p_td = spy_price_map.get(td, None)
        if p_td:
            last_price = p_td
        spy_buyhold_equity.append({
            'date': td,
            'equity': bh_cash + bh_shares * last_price,
        })

    # Estadísticas de señales
    total_signals = sum(e.get('signals', 0) for e in daily_equity)
    days_with_signals = sum(
        1 for e in daily_equity if e.get('signals', 0) > 0
    )

    # Distribución de exit reasons
    exit_reasons = {}
    for t in closed_trades:
        reason = t.exit_reason or 'unknown'
        exit_reasons[reason] = exit_reasons.get(reason, 0) + 1

    # Tickers más operados
    ticker_counts = {}
    for t in closed_trades:
        ticker_counts[t.ticker] = ticker_counts.get(t.ticker, 0) + 1
    top_tickers = sorted(
        ticker_counts.items(), key=lambda x: x[1], reverse=True
    )[:10]

    metrics = {
        'strategy': 'Scan Intradía (50 tickers)',
        'total_trades': total_trades,
        'winning_trades': len(wins),
        'losing_trades': len(losses),
        'win_rate': round(
            (len(wins) / total_trades * 100) if total_trades > 0 else 0, 2
        ),
        'avg_win': round(np.mean(wins), 2) if wins else 0,
        'avg_loss': round(np.mean(losses), 2) if losses else 0,
        'profit_factor': (
            round(gross_wins / gross_losses, 2)
            if gross_losses > 0 else 0
        ),
        'total_pnl_net': round(sum(pnls), 2) if pnls else 0,
        'max_drawdown_pct': round(max_dd, 2),
        'sharpe_ratio': round(sharpe, 3),
        'final_capital': round(final_equity, 2),
        'total_return_pct': round(total_return, 2),
        'cagr_pct': round(cagr, 2),
        'spy_buyhold_return': spy_buyhold_return,
        'alpha_vs_spy': (
            round(total_return - spy_buyhold_return, 2)
            if spy_buyhold_return else None
        ),
        'days_in_spy': sum(
            1 for e in daily_equity if e.get('in_spy', False)
        ),
        'days_in_cash': sum(
            1 for e in daily_equity if not e.get('in_spy', False)
        ),
        # Estadísticas de escaneo
        'total_signals': total_signals,
        'days_with_signals': days_with_signals,
        'avg_signals_per_day': (
            round(total_signals / total_days, 2)
            if total_days > 0 else 0
        ),
        'exit_reasons': exit_reasons,
        'top_tickers': top_tickers,
        # Data para gráficos
        'trades': [t.to_dict() for t in closed_trades],
        'daily_equity': daily_equity,
        'spy_buyhold_equity': spy_buyhold_equity,
        'params': {
            **p,
            'spy_fast_sma': spy_fast,
            'spy_slow_sma': spy_slow,
        },
        'start_date': str(start_date),
        'end_date': str(end_date),
    }

    if progress_callback:
        progress_callback(100, "Scan intradía completado")

    return metrics
