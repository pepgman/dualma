"""
================================================================================
DASHBOARD.PY — Interfaz principal (Streamlit)
================================================================================
Todo se controla desde aquí:
  - Configurar parámetros
  - Seleccionar periodos
  - Lanzar backtests
  - Lanzar optimización
  - Visualizar resultados (heatmap, trades, gráfico con señales)

Ejecutar: streamlit run dashboard.py
================================================================================
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from datetime import date, timedelta

from config import STRATEGY_DEFAULTS, OPTIMIZATION_RANGES
from engine import (
    get_connection, get_date_range, get_preset_periods,
    run_backtest, run_backtest_multi, get_monthly_pnl, load_ticker_range,
    add_indicators,
)
from engine_spy import run_backtest_spy_enhanced
from optimizer import run_optimization, generate_param_grid

# ==============================================================================
# CONFIGURACIÓN DE PÁGINA
# ==============================================================================

st.set_page_config(
    page_title="Dual MA Momentum",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==============================================================================
# ESTADO INICIAL
# ==============================================================================

if 'backtest_results' not in st.session_state:
    st.session_state.backtest_results = None

if 'optimization_results' not in st.session_state:
    st.session_state.optimization_results = None

# ==============================================================================
# SIDEBAR — PARÁMETROS Y CONTROLES
# ==============================================================================

st.sidebar.title("⚙️ Configuración")

# Conexión a BD
try:
    con = get_connection()
    db_min, db_max = get_date_range(con)
    preset_periods = get_preset_periods(con)
    con.close()
    st.sidebar.success(f"BD conectada: {db_min} → {db_max}")
except Exception as e:
    st.sidebar.error(f"Error de conexión: {e}")
    st.stop()

# --- Periodo ---
st.sidebar.subheader("📅 Periodo")

period_labels = [p['label'] for p in preset_periods] + ["Personalizado"]
selected_period = st.sidebar.selectbox("Periodo", period_labels)

if selected_period == "Personalizado":
    col1, col2 = st.sidebar.columns(2)
    start_date = col1.date_input("Desde", value=db_max - timedelta(days=180), min_value=db_min, max_value=db_max)
    end_date = col2.date_input("Hasta", value=db_max, min_value=db_min, max_value=db_max)
else:
    period = next(p for p in preset_periods if p['label'] == selected_period)
    start_date = period['start']
    end_date = period['end']
    st.sidebar.caption(f"{start_date} → {end_date}")

# --- Versión de estrategia ---
st.sidebar.subheader("🔀 Versión")
strategy_version = st.sidebar.radio(
    "Modo de operación",
    ["Single Ticker", "Multi Ticker", "SPY Enhanced"],
    help="Single: 1 ticker/día. Multi: top N tickers/día. SPY Enhanced: base en SPY + momentum + protección.",
)

if strategy_version in ["Multi Ticker", "SPY Enhanced"]:
    num_tickers = st.sidebar.slider(
        "Tickers por día (top N)",
        min_value=1, max_value=10, value=3, step=1,
    )
else:
    num_tickers = 1

if strategy_version == "SPY Enhanced":
    st.sidebar.subheader("🛡️ Protección SPY")
    enable_protection = st.sidebar.checkbox(
        "Activar protección",
        value=False,
        help="Cuando activa, vende todo el SPY si SMA rápida cruza por debajo de SMA lenta (datos diarios).",
    )
    if enable_protection:
        spy_fast_sma = st.sidebar.slider(
            "SMA Rápida SPY (días)",
            min_value=10, max_value=100, value=50, step=10,
            help="Media móvil rápida sobre datos DIARIOS del SPY",
        )
        spy_slow_sma = st.sidebar.slider(
            "SMA Lenta SPY (días)",
            min_value=50, max_value=300, value=200, step=10,
            help="Media móvil lenta sobre datos DIARIOS del SPY",
        )
    else:
        spy_fast_sma = 50
        spy_slow_sma = 200
    spy_allocation = 0.9
else:
    spy_fast_sma = 50
    spy_slow_sma = 200
    spy_allocation = 0.9
    enable_protection = False

# --- Parámetros de estrategia ---
st.sidebar.subheader("📊 Parámetros de Estrategia")

fast_period = st.sidebar.slider(
    "SMA Rápida (barras 1min)",
    min_value=15, max_value=200, value=STRATEGY_DEFAULTS['fast_period'], step=15,
)
slow_period = st.sidebar.slider(
    "SMA Lenta (barras 1min)",
    min_value=60, max_value=500, value=STRATEGY_DEFAULTS['slow_period'], step=15,
)

if fast_period >= slow_period:
    st.sidebar.warning("⚠️ SMA Rápida debe ser menor que SMA Lenta")

atr_multiplier = st.sidebar.slider(
    "ATR Multiplier (stop distance)",
    min_value=1.0, max_value=5.0, value=STRATEGY_DEFAULTS['atr_multiplier'], step=0.5,
)

with st.sidebar.expander("Parámetros avanzados"):
    adx_threshold = st.slider(
        "Umbral ADX", min_value=10, max_value=40,
        value=STRATEGY_DEFAULTS['adx_threshold'], step=5,
    )
    vol_multiplier = st.slider(
        "Multiplicador Volumen", min_value=1.0, max_value=2.0,
        value=STRATEGY_DEFAULTS['vol_multiplier'], step=0.1,
    )
    risk_per_trade = st.slider(
        "Riesgo por operación (%)", min_value=0.5, max_value=5.0,
        value=STRATEGY_DEFAULTS['risk_per_trade'] * 100, step=0.5,
    ) / 100
    max_positions = st.slider(
        "Posiciones simultáneas máx.", min_value=1, max_value=10,
        value=STRATEGY_DEFAULTS['max_positions'],
    )
    initial_capital = st.number_input(
        "Capital inicial ($)", min_value=1000, max_value=1000000,
        value=STRATEGY_DEFAULTS['initial_capital'], step=1000,
    )
    enable_pullback = st.checkbox(
        "Activar Pullback Entry",
        value=False,
        help="Añade entradas en pullbacks a la SMA rápida durante tendencias alcistas. Genera más trades.",
    )
    cutoff_time = st.text_input(
        "Hora límite apertura (HH:MM ET)",
        value="14:30",
        help="No abrir trades nuevos después de esta hora. Formato 24h. Vacío = sin límite.",
    )

# Compilar parámetros
current_params = {
    'fast_period': fast_period,
    'slow_period': slow_period,
    'atr_multiplier': atr_multiplier,
    'adx_threshold': adx_threshold,
    'vol_multiplier': vol_multiplier,
    'risk_per_trade': risk_per_trade,
    'max_positions': max_positions,
    'initial_capital': initial_capital,
    'enable_pullback': enable_pullback,
    'enable_protection': enable_protection,
    'cutoff_time': cutoff_time if cutoff_time.strip() else None,
}

# --- Botones de acción ---
st.sidebar.divider()

col_bt, col_opt = st.sidebar.columns(2)

run_bt = col_bt.button("▶️ Backtest", use_container_width=True, type="primary")

grid_size = len(generate_param_grid())
run_opt = col_opt.button(
    f"🔧 Optimizar ({grid_size})",
    use_container_width=True,
    help=f"Prueba {grid_size} combinaciones de parámetros",
)

# ==============================================================================
# TÍTULO PRINCIPAL
# ==============================================================================

st.title("📈 Dual MA Momentum — Dashboard")
if strategy_version == "SPY Enhanced":
    mode_label = f"SPY Enhanced (top {num_tickers})"
elif strategy_version == "Multi Ticker":
    mode_label = f"Multi Ticker (top {num_tickers})"
else:
    mode_label = "Single Ticker"
st.caption(f"Periodo: **{start_date}** → **{end_date}** | Capital: **${initial_capital:,.0f}** | {mode_label} | Solo LONG | Intradía")

# ==============================================================================
# EJECUTAR BACKTEST
# ==============================================================================

if run_bt:
    if fast_period >= slow_period:
        st.error("SMA Rápida debe ser menor que SMA Lenta. Ajusta los parámetros.")
    else:
        progress_bar = st.progress(0, text="Iniciando backtest...")

        def update_progress(pct, msg):
            progress_bar.progress(pct, text=msg)

        with st.spinner("Ejecutando backtest..."):
            if strategy_version == "SPY Enhanced":
                results = run_backtest_spy_enhanced(
                    params=current_params,
                    start_date=str(start_date),
                    end_date=str(end_date),
                    num_tickers=num_tickers,
                    spy_fast=spy_fast_sma,
                    spy_slow=spy_slow_sma,
                    spy_allocation=spy_allocation,
                    progress_callback=update_progress,
                )
            elif strategy_version == "Multi Ticker":
                results = run_backtest_multi(
                    params=current_params,
                    start_date=str(start_date),
                    end_date=str(end_date),
                    num_tickers=num_tickers,
                    progress_callback=update_progress,
                )
            else:
                results = run_backtest(
                    params=current_params,
                    start_date=str(start_date),
                    end_date=str(end_date),
                    progress_callback=update_progress,
                )

        progress_bar.empty()

        if 'error' in results:
            st.error(results['error'])
        else:
            st.session_state.backtest_results = results
            st.success(
                f"Backtest completado: {results['total_trades']} trades | "
                f"Retorno: {results['total_return_pct']:.2f}% | "
                f"Sharpe: {results['sharpe_ratio']:.3f}"
            )

# ==============================================================================
# EJECUTAR OPTIMIZACIÓN
# ==============================================================================

if run_opt:
    progress_bar = st.progress(0, text="Iniciando optimización...")

    def update_opt_progress(pct, msg):
        progress_bar.progress(pct, text=msg)

    with st.spinner(f"Optimizando {grid_size} combinaciones..."):
        opt_results = run_optimization(
            start_date=str(start_date),
            end_date=str(end_date),
            progress_callback=update_opt_progress,
        )

    progress_bar.empty()

    if 'error' in opt_results and not opt_results.get('best_params'):
        st.error(opt_results['error'])
    else:
        st.session_state.optimization_results = opt_results
        bp = opt_results['best_params']
        bm = opt_results['best_metrics']
        st.success(
            f"Optimización completada: {opt_results['valid_results']}/{opt_results['total_combinations']} válidas | "
            f"Mejor: fast={bp['fast_period']}, slow={bp['slow_period']}, ATR×{bp['atr_multiplier']} → "
            f"Retorno: {bm['total_return_pct']:.2f}%"
        )

# ==============================================================================
# MOSTRAR RESULTADOS DE OPTIMIZACIÓN
# ==============================================================================

if st.session_state.optimization_results is not None:
    opt = st.session_state.optimization_results

    if opt.get('best_params'):
        with st.expander("🔧 Resultados de Optimización", expanded=True):
            bp = opt['best_params']
            bm = opt['best_metrics']

            st.subheader("Mejores parámetros encontrados")
            col1, col2, col3 = st.columns(3)
            col1.metric("SMA Rápida", bp['fast_period'])
            col2.metric("SMA Lenta", bp['slow_period'])
            col3.metric("ATR Multiplier", f"×{bp['atr_multiplier']}")

            col4, col5, col6, col7 = st.columns(4)
            col4.metric("Retorno Neto", f"${bm['total_pnl_net']:,.2f}")
            col5.metric("Sharpe", f"{bm['sharpe_ratio']:.3f}")
            col6.metric("Max Drawdown", f"{bm['max_drawdown_pct']:.1f}%")
            col7.metric("Win Rate", f"{bm['win_rate']:.1f}%")

            # Tabla de todos los resultados
            st.subheader("Todas las combinaciones")
            df_opt = opt['results'].copy()
            df_opt.columns = [
                'SMA Rápida', 'SMA Lenta', 'ATR Mult.',
                'Retorno %', 'PnL Neto $', 'Sharpe',
                'Max DD %', 'Win Rate %', 'Profit Factor', 'Trades'
            ]
            st.dataframe(
                df_opt.style.format({
                    'Retorno %': '{:.2f}',
                    'PnL Neto $': '{:,.2f}',
                    'Sharpe': '{:.3f}',
                    'Max DD %': '{:.1f}',
                    'Win Rate %': '{:.1f}',
                    'Profit Factor': '{:.2f}',
                }),
                use_container_width=True,
                height=300,
            )

# ==============================================================================
# MOSTRAR RESULTADOS DEL BACKTEST
# ==============================================================================

if st.session_state.backtest_results is not None:
    results = st.session_state.backtest_results

    # ------------------------------------------------------------------
    # MÉTRICAS PRINCIPALES
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("📊 Métricas del Backtest")

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Capital Final", f"${results['final_capital']:,.2f}")
    c2.metric("Retorno Total", f"{results['total_return_pct']:.2f}%")
    c3.metric("Sharpe Ratio", f"{results['sharpe_ratio']:.3f}")
    c4.metric("Max Drawdown", f"{results['max_drawdown_pct']:.1f}%")
    c5.metric("Win Rate", f"{results['win_rate']:.1f}%")
    c6.metric("Profit Factor", f"{results['profit_factor']:.2f}")

    c7, c8, c9, c10, c11, c12 = st.columns(6)
    c7.metric("Total Trades", results['total_trades'])
    c8.metric("Ganadores", results['winning_trades'])
    c9.metric("Perdedores", results['losing_trades'])
    c10.metric("Ganancia Media", f"${results['avg_win']:.2f}")
    c11.metric("Pérdida Media", f"${results['avg_loss']:.2f}")
    c12.metric("CAGR", f"{results['cagr_pct']:.2f}%")

    # Utilización de capital
    avg_util = results.get('avg_capital_utilization', 0)
    st.metric("📊 Capital Utilizado (media)", f"{avg_util:.1f}%",
              help="Porcentaje medio del capital que está invertido vs parado")

    # SPY Enhanced specific metrics
    if results.get('days_in_spy') is not None:
        st.divider()
        st.subheader("🛡️ Métricas SPY Enhanced")
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Días en SPY", results['days_in_spy'])
        s2.metric("Días en Cash", results['days_in_cash'])
        s3.metric("% Tiempo en SPY", f"{results['spy_pct']:.1f}%")
        if results.get('spy_buyhold_return') is not None:
            s4.metric("SPY Buy&Hold", f"{results['spy_buyhold_return']:.2f}%",
                      delta=f"{results['total_return_pct'] - results['spy_buyhold_return']:.2f}% vs B&H",
                      help="Retorno de simplemente comprar y mantener SPY todo el periodo")

    # ------------------------------------------------------------------
    # GRÁFICO DE UTILIZACIÓN DE CAPITAL
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("💼 Utilización del Capital")

    if results.get('daily_equity'):
        df_util = pd.DataFrame(results['daily_equity'])
        if 'invested_pct' in df_util.columns:
            df_util['date'] = pd.to_datetime(df_util['date'])

            fig_util = go.Figure()

            fig_util.add_trace(go.Scatter(
                x=df_util['date'],
                y=df_util['invested_pct'],
                mode='lines',
                name='% Invertido',
                line=dict(color='#f59e0b', width=1.5),
                fill='tozeroy',
                fillcolor='rgba(245, 158, 11, 0.15)',
            ))

            # Línea de media
            fig_util.add_hline(
                y=avg_util,
                line_dash="dash", line_color="#ef4444",
                annotation_text=f"Media: {avg_util:.1f}%",
            )

            fig_util.update_layout(
                title="Capital Invertido vs Libre (%)",
                xaxis_title="Fecha",
                yaxis_title="% del Capital Invertido",
                yaxis=dict(range=[0, 100]),
                height=350,
            )

            st.plotly_chart(fig_util, use_container_width=True)

    # ------------------------------------------------------------------
    # TICKER SELECCIONADO DIARIAMENTE
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("🎯 Ticker seleccionado por día")

    if results.get('daily_tickers'):
        df_tickers = pd.DataFrame(results['daily_tickers'])
        df_tickers = df_tickers[df_tickers['ticker'].notna()]

        if not df_tickers.empty:
            # Tabla compacta
            df_tickers_display = df_tickers.copy()
            df_tickers_display['date'] = pd.to_datetime(df_tickers_display['date']).dt.strftime('%Y-%m-%d')
            df_tickers_display.columns = ['Fecha', 'Ticker', 'Score']
            st.dataframe(
                df_tickers_display.style.format({'Score': lambda x: f'{x:.4f}' if pd.notna(x) else '-'}),
                use_container_width=True,
                height=250,
            )

            # Frecuencia de selección
            ticker_counts = df_tickers['ticker'].value_counts().head(15)
            fig_ticker = px.bar(
                x=ticker_counts.index,
                y=ticker_counts.values,
                labels={'x': 'Ticker', 'y': 'Días seleccionado'},
                title='Top 15 Tickers más seleccionados',
            )
            fig_ticker.update_layout(height=350)
            st.plotly_chart(fig_ticker, use_container_width=True)

    # ------------------------------------------------------------------
    # HEATMAP PnL MENSUAL
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("🗓️ PnL Mensual (Heatmap)")

    trades_list = results.get('trades', [])
    if trades_list:
        monthly_pnl = get_monthly_pnl(trades_list)

        if not monthly_pnl.empty:
            # Pivot para heatmap: filas = año, columnas = mes
            month_names = {
                1: 'Ene', 2: 'Feb', 3: 'Mar', 4: 'Abr',
                5: 'May', 6: 'Jun', 7: 'Jul', 8: 'Ago',
                9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dic'
            }
            monthly_pnl['month_name'] = monthly_pnl['month'].map(month_names)

            pivot = monthly_pnl.pivot(index='year', columns='month', values='pnl').fillna(0)
            pivot.columns = [month_names.get(m, m) for m in pivot.columns]

            # Añadir total anual
            pivot['TOTAL'] = pivot.sum(axis=1)

            # Heatmap con Plotly
            fig_heat = go.Figure(data=go.Heatmap(
                z=pivot.values,
                x=pivot.columns.tolist(),
                y=[str(y) for y in pivot.index.tolist()],
                text=[[f"${v:,.0f}" for v in row] for row in pivot.values],
                texttemplate="%{text}",
                textfont={"size": 11},
                colorscale=[
                    [0, '#ef4444'],
                    [0.5, '#ffffff'],
                    [1, '#22c55e'],
                ],
                zmid=0,
                showscale=True,
                colorbar=dict(title="PnL ($)"),
            ))

            fig_heat.update_layout(
                title="PnL Mensual ($)",
                height=max(250, len(pivot) * 60 + 100),
                yaxis=dict(autorange='reversed'),
            )

            st.plotly_chart(fig_heat, use_container_width=True)
        else:
            st.info("No hay datos mensuales para mostrar")
    else:
        st.info("No hay trades para mostrar")

    # ------------------------------------------------------------------
    # TABLA DE OPERACIONES
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("📋 Tabla de Operaciones")

    if trades_list:
        df_trades = pd.DataFrame(trades_list)

        # Formatear para visualización
        df_display = df_trades[[
            'date', 'ticker', 'entry_time', 'entry_price',
            'exit_time', 'exit_price', 'shares', 'pnl_net',
            'commission', 'exit_reason'
        ]].copy()

        df_display.columns = [
            'Fecha', 'Ticker', 'Entrada', 'Precio Entrada',
            'Salida', 'Precio Salida', 'Acciones', 'PnL Neto',
            'Comisión', 'Motivo Salida'
        ]

        # Color por PnL
        def color_pnl(val):
            if pd.isna(val):
                return ''
            if val > 0:
                return 'color: #22c55e'
            elif val < 0:
                return 'color: #ef4444'
            return ''

        st.dataframe(
            df_display.style
                .applymap(color_pnl, subset=['PnL Neto'])
                .format({
                    'Precio Entrada': lambda x: f'${x:.2f}' if pd.notna(x) else '-',
                    'Precio Salida': lambda x: f'${x:.2f}' if pd.notna(x) else '-',
                    'PnL Neto': lambda x: f'${x:,.2f}' if pd.notna(x) else '-',
                    'Comisión': lambda x: f'${x:.2f}' if pd.notna(x) else '-',
                }),
            use_container_width=True,
            height=400,
        )

        # Resumen por motivo de salida
        exit_counts = df_trades['exit_reason'].value_counts()
        col_a, col_b = st.columns(2)
        with col_a:
            fig_exit = px.pie(
                values=exit_counts.values,
                names=exit_counts.index,
                title="Motivos de salida",
            )
            fig_exit.update_layout(height=300)
            st.plotly_chart(fig_exit, use_container_width=True)

        with col_b:
            # Distribución de PnL
            fig_dist = px.histogram(
                df_trades, x='pnl_net', nbins=30,
                title="Distribución de PnL por trade",
                labels={'pnl_net': 'PnL Neto ($)'},
                color_discrete_sequence=['#3b82f6'],
            )
            fig_dist.add_vline(x=0, line_dash="dash", line_color="red")
            fig_dist.update_layout(height=300)
            st.plotly_chart(fig_dist, use_container_width=True)

    # ------------------------------------------------------------------
    # GRÁFICO DE PRECIO CON SEÑALES
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("📈 Gráfico de Precio con Señales")

    if trades_list:
        # Selector de trade para visualizar
        trade_options = [
            f"{t['date']} | {t['ticker']} | PnL: ${t['pnl_net']:,.2f} ({t['exit_reason']})"
            for t in trades_list
        ]
        selected_trade_idx = st.selectbox(
            "Selecciona una operación para ver el gráfico:",
            range(len(trade_options)),
            format_func=lambda i: trade_options[i],
        )

        trade = trades_list[selected_trade_idx]

        # Cargar datos del día del trade
        try:
            con = get_connection()
            trade_date = pd.to_datetime(trade['date']).date()
            lookback = trade_date - timedelta(days=8)

            df_chart = load_ticker_range(con, trade['ticker'], lookback, trade_date)
            con.close()

            if not df_chart.empty:
                df_chart = add_indicators(df_chart, results['params'])

                # Filtrar solo el día del trade para el gráfico principal
                df_chart['bar_date'] = pd.to_datetime(df_chart['ts']).dt.date
                df_day = df_chart[df_chart['bar_date'] == trade_date].copy()

                if not df_day.empty:
                    fig_price = go.Figure()

                    # Precio (candlestick)
                    fig_price.add_trace(go.Candlestick(
                        x=df_day['ts'],
                        open=df_day['open'],
                        high=df_day['high'],
                        low=df_day['low'],
                        close=df_day['close'],
                        name='Precio',
                        increasing_line_color='#22c55e',
                        decreasing_line_color='#ef4444',
                    ))

                    # SMA rápida
                    fig_price.add_trace(go.Scatter(
                        x=df_day['ts'], y=df_day['sma_fast'],
                        name=f"SMA {results['params']['fast_period']}",
                        line=dict(color='#3b82f6', width=1.5),
                    ))

                    # SMA lenta
                    fig_price.add_trace(go.Scatter(
                        x=df_day['ts'], y=df_day['sma_slow'],
                        name=f"SMA {results['params']['slow_period']}",
                        line=dict(color='#f59e0b', width=1.5),
                    ))

                    # Señal de entrada
                    fig_price.add_trace(go.Scatter(
                        x=[trade['entry_time']],
                        y=[trade['entry_price']],
                        mode='markers',
                        marker=dict(symbol='triangle-up', size=14, color='#22c55e'),
                        name=f"Entrada ${trade['entry_price']:.2f}",
                    ))

                    # Señal de salida
                    if trade['exit_time']:
                        fig_price.add_trace(go.Scatter(
                            x=[trade['exit_time']],
                            y=[trade['exit_price']],
                            mode='markers',
                            marker=dict(symbol='triangle-down', size=14, color='#ef4444'),
                            name=f"Salida ${trade['exit_price']:.2f} ({trade['exit_reason']})",
                        ))

                    # Stop loss línea
                    fig_price.add_hline(
                        y=trade['stop_loss'],
                        line_dash="dot", line_color="red",
                        annotation_text=f"Stop: ${trade['stop_loss']:.2f}",
                    )

                    pnl_color = '#22c55e' if trade['pnl_net'] > 0 else '#ef4444'
                    fig_price.update_layout(
                        title=f"{trade['ticker']} — {trade['date']} | "
                              f"PnL: <span style='color:{pnl_color}'>${trade['pnl_net']:,.2f}</span>",
                        xaxis_title="Hora",
                        yaxis_title="Precio ($)",
                        height=500,
                        xaxis_rangeslider_visible=False,
                    )

                    st.plotly_chart(fig_price, use_container_width=True)
                else:
                    st.warning("No hay datos intradía para este trade")
            else:
                st.warning("No se pudieron cargar datos para el gráfico")

        except Exception as e:
            st.error(f"Error al cargar gráfico: {e}")

    # ------------------------------------------------------------------
    # EQUITY CURVE
    # ------------------------------------------------------------------
    st.divider()
    st.subheader("💰 Curva de Capital")

    if results.get('daily_equity'):
        df_equity = pd.DataFrame(results['daily_equity'])
        df_equity['date'] = pd.to_datetime(df_equity['date'])

        fig_equity = go.Figure()

        # Estrategia
        fig_equity.add_trace(go.Scatter(
            x=df_equity['date'],
            y=df_equity['equity'],
            mode='lines',
            name='SPY Enhanced' if results.get('spy_buyhold_equity') else 'Estrategia',
            line=dict(color='#3b82f6', width=2),
            fill='tozeroy',
            fillcolor='rgba(59, 130, 246, 0.1)',
        ))

        # SPY Buy & Hold comparison (solo si existe)
        if results.get('spy_buyhold_equity'):
            df_bh = pd.DataFrame(results['spy_buyhold_equity'])
            df_bh['date'] = pd.to_datetime(df_bh['date'])

            fig_equity.add_trace(go.Scatter(
                x=df_bh['date'],
                y=df_bh['equity'],
                mode='lines',
                name=f"SPY Buy & Hold ({results.get('spy_buyhold_return', 0):.1f}%)",
                line=dict(color='#f59e0b', width=2, dash='dot'),
            ))

            # Marcar zonas donde estamos en cash (protección activa)
            if 'in_spy' in df_equity.columns:
                cash_periods = df_equity[df_equity['in_spy'] == False]
                if not cash_periods.empty:
                    for _, row in cash_periods.iterrows():
                        fig_equity.add_vrect(
                            x0=row['date'], x1=row['date'] + pd.Timedelta(days=1),
                            fillcolor='rgba(239, 68, 68, 0.08)',
                            line_width=0,
                        )
                    # Añadir una entrada invisible para la leyenda
                    fig_equity.add_trace(go.Scatter(
                        x=[None], y=[None],
                        mode='markers',
                        marker=dict(size=10, color='rgba(239, 68, 68, 0.3)', symbol='square'),
                        name='Protección activa (cash)',
                    ))

        # Línea de capital inicial
        fig_equity.add_hline(
            y=initial_capital,
            line_dash="dash", line_color="gray",
            annotation_text=f"Capital inicial: ${initial_capital:,.0f}",
        )

        fig_equity.update_layout(
            title="SPY Enhanced vs SPY Buy & Hold" if results.get('spy_buyhold_equity') else "Evolución del Capital",
            xaxis_title="Fecha",
            yaxis_title="Capital ($)",
            height=450,
            legend=dict(yanchor="top", y=0.99, xanchor="left", x=0.01),
        )

        st.plotly_chart(fig_equity, use_container_width=True)

# ==============================================================================
# ESTADO VACÍO
# ==============================================================================

if st.session_state.backtest_results is None and st.session_state.optimization_results is None:
    st.info(
        "👈 Configura los parámetros en la barra lateral y pulsa "
        "**▶️ Backtest** para ejecutar, o **🔧 Optimizar** para "
        "encontrar los mejores parámetros."
    )

    # Mostrar parámetros actuales
    with st.expander("Parámetros actuales"):
        col1, col2 = st.columns(2)
        with col1:
            st.write("**Estrategia**")
            st.write(f"- SMA Rápida: {fast_period} barras")
            st.write(f"- SMA Lenta: {slow_period} barras")
            st.write(f"- ATR Multiplier: ×{atr_multiplier}")
            st.write(f"- Umbral ADX: {adx_threshold}")
            st.write(f"- Multiplicador Volumen: ×{vol_multiplier}")
        with col2:
            st.write("**Riesgo**")
            st.write(f"- Riesgo por trade: {risk_per_trade*100:.1f}%")
            st.write(f"- Max posiciones: {max_positions}")
            st.write(f"- Capital: ${initial_capital:,.0f}")
            st.write(f"- Dirección: Solo LONG")
            st.write(f"- Cierre: Intradía (15:55)")
