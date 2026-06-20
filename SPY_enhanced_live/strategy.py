# =============================================================================
# SPY Enhanced Live — modules/strategy.py
# Lógica intradía: monitorea barras 1min, detecta señales, gestiona posiciones.
# Replica exactamente el bucle de engine.py run_backtest() lines 493-602.
# =============================================================================

import time
import logging
import threading
from datetime import datetime, timedelta
from typing import Optional, Dict, List

import pandas as pd
import numpy as np
import pytz

from config import STRATEGY, CUTOFF_TIME_ET, FORCE_CLOSE_ET, TICK_INTERVAL_SECONDS
from modules.indicators import add_indicators
from modules.data_manager import LiveBarAggregator, load_historical_bars
from modules.connection import conn_manager
from modules.execution import calc_shares, place_market_buy, place_market_sell, wait_for_fill
import db

logger = logging.getLogger(__name__)
ET = pytz.timezone("US/Eastern")


class LivePosition:
    """Posición abierta con trailing stop gestionado en software."""

    def __init__(self, trade_id: int, ticker: str, entry_price: float,
                 shares: int, initial_stop: float, ibkr_order_id: int):
        self.trade_id = trade_id
        self.ticker = ticker
        self.entry_price = entry_price
        self.shares = shares
        self.stop_loss = initial_stop
        self.initial_stop = initial_stop
        self.ibkr_order_id = ibkr_order_id

    def update_trailing_stop(self, current_price: float, atr: float):
        """
        Actualizar trailing stop — engine.py lines 519-523:
            new_stop = current_price - (atr * atr_multiplier)
            if new_stop > trade.stop_loss:
                trade.stop_loss = new_stop

        ATR solo cambia cada 15min (ffill), pero el stop se evalúa cada barra.
        """
        if atr > 0:
            new_stop = current_price - (atr * STRATEGY['atr_multiplier'])
            if new_stop > self.stop_loss:
                self.stop_loss = new_stop


class StrategyEngine:
    """
    Motor de estrategia intradía.

    Flujo por día:
    1. Pre-market: recibe best_ticker del scoring D-1
    2. 09:30: carga barras históricas (195+) en LiveBarAggregator
    3. 09:30-15:55: loop cada TICK_INTERVAL_SECONDS
       - Pedir snapshot IBKR
       - Agregar tick al bar aggregator
       - Cuando cierra barra 1min: recalcular indicadores, evaluar señales
    4. 15:55: cierre forzado
    """

    def __init__(self):
        self.best_ticker: Optional[str] = None
        self.best_score: Optional[float] = None
        self.aggregator: Optional[LiveBarAggregator] = None
        self.positions: List[LivePosition] = []
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_bar_count = 0  # Para detectar nueva barra cerrada
        self._last_atr = 0.0     # Último ATR conocido (cambia cada 15min)

    def set_daily_ticker(self, ticker: str, score: float):
        """Llamado por scheduler tras el scoring D-1."""
        self.best_ticker = ticker
        self.best_score = score
        logger.info(f"Ticker del día: {ticker} score={score}")

    def start_intraday(self):
        """Arranca el loop intradía en un hilo separado."""
        if self._running:
            logger.warning("Strategy ya corriendo")
            return
        if not self.best_ticker:
            logger.warning("Sin ticker seleccionado — no se inicia strategy")
            return

        self._running = True
        self._thread = threading.Thread(
            target=self._intraday_loop, name="StrategyLoop", daemon=True
        )
        self._thread.start()
        logger.info(f"Strategy loop iniciado para {self.best_ticker}")

    def stop_intraday(self):
        """Detiene el loop intradía."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=10)
        logger.info("Strategy loop detenido")

    def _intraday_loop(self):
        """
        Loop principal. Se ejecuta de 09:30 a 15:55 ET.
        """
        ticker = self.best_ticker

        # 1. Cargar barras históricas en el aggregator
        hist_bars = load_historical_bars(ticker, num_bars=250)
        self.aggregator = LiveBarAggregator(ticker, max_bars=300)
        for bar in hist_bars:
            self.aggregator.bars.append(bar)
        self._last_bar_count = self.aggregator.bar_count

        logger.info(f"Barras históricas cargadas: {len(hist_bars)} para {ticker}")
        db.log_event("INFO", f"Intraday iniciado: {ticker}",
                     f"barras_históricas={len(hist_bars)} score={self.best_score}")

        # 2. Recuperar posiciones abiertas de BD (por si hubo reinicio)
        self._recover_positions()

        # 3. Loop principal
        cutoff_h, cutoff_m = [int(x) for x in CUTOFF_TIME_ET.split(':')]
        close_h, close_m = [int(x) for x in FORCE_CLOSE_ET.split(':')]

        while self._running:
            try:
                now = datetime.now(ET)

                # Fuera de horario → parar
                if now.hour >= close_h and now.minute >= close_m:
                    self._force_close_all(now)
                    break

                # Solo operar en sesión regular
                if now.hour < 9 or (now.hour == 9 and now.minute < 30):
                    time.sleep(1)
                    continue

                # Pedir snapshot de precio
                app = conn_manager.app
                if app is None or not app.connected:
                    time.sleep(TICK_INTERVAL_SECONDS)
                    continue

                price = app.get_snapshot_price(ticker, timeout=5)
                if price is None or price <= 0:
                    time.sleep(TICK_INTERVAL_SECONDS)
                    continue

                # Agregar tick al aggregator
                self.aggregator.add_tick(price, volume=0, timestamp=now.replace(tzinfo=None))

                # ¿Nueva barra cerrada?
                if self.aggregator.bar_count > self._last_bar_count:
                    self._last_bar_count = self.aggregator.bar_count
                    self._on_new_bar(now)

                # Evaluar stop loss en cada tick (no solo en nueva barra)
                # engine.py evalúa en cada barra, pero en live con ticks cada 5s
                # es más seguro evaluar en cada tick
                self._check_stops(price, now)

                time.sleep(TICK_INTERVAL_SECONDS)

            except Exception as e:
                logger.error(f"Error en strategy loop: {e}", exc_info=True)
                db.log_event("ERROR", "Strategy loop error", str(e))
                time.sleep(TICK_INTERVAL_SECONDS)

        self._running = False
        logger.info("Strategy loop terminado")

    def _on_new_bar(self, now: datetime):
        """
        Se llama cada vez que cierra una barra de 1min.
        Recalcula indicadores y evalúa señales de entrada/salida.
        """
        ticker = self.best_ticker
        df = self.aggregator.get_dataframe()

        if len(df) < STRATEGY['slow_period'] + 5:
            return  # No hay suficientes barras para indicadores

        # Calcular indicadores — idéntico a engine.py add_indicators()
        params = {
            'fast_period': STRATEGY['fast_period'],
            'slow_period': STRATEGY['slow_period'],
            'vol_period': STRATEGY['vol_period'],
            'adx_period': STRATEGY['adx_period'],
            'atr_period': STRATEGY['atr_period'],
        }
        df_ind = add_indicators(df, params)
        last = df_ind.iloc[-1]

        # Guardar último ATR conocido
        if not pd.isna(last['atr']) and last['atr'] > 0:
            self._last_atr = float(last['atr'])

        # ── GESTIONAR POSICIONES ABIERTAS ──
        for pos in self.positions[:]:
            # 1. Actualizar trailing stop (ATR cambia cada 15min, ffill)
            pos.update_trailing_stop(float(last['close']), self._last_atr)

            # 2. Cruce bajista → cerrar (engine.py lines 534-541)
            if last['crossover'] == -1:
                self._close_position(pos, float(last['close']), 'cruce_bajista', now)
                continue

        # ── BUSCAR NUEVAS ENTRADAS ──
        if len(self.positions) >= STRATEGY['max_positions']:
            return

        # No abrir después del cutoff (engine.py line 548)
        cutoff_h, cutoff_m = [int(x) for x in CUTOFF_TIME_ET.split(':')]
        if now.hour > cutoff_h or (now.hour == cutoff_h and now.minute >= cutoff_m):
            return

        # No abrir si ya hay posición en este ticker
        if any(p.ticker == ticker for p in self.positions):
            return

        # Verificar indicadores válidos
        if pd.isna(last['adx']) or pd.isna(last['atr']) or pd.isna(last['sma_fast']):
            return

        # Señal de entrada — engine.py lines 555-559
        crossover_signal = (
            last['crossover'] == 1
            and last['volume'] > last['vol_sma'] * STRATEGY['vol_multiplier']
            and last['adx'] > STRATEGY['adx_threshold']
            and last['atr'] > 0
        )

        if crossover_signal:
            self._open_position(ticker, float(last['close']), self._last_atr, now)

    def _check_stops(self, current_price: float, now: datetime):
        """
        Evaluar trailing stop en cada tick — engine.py lines 525-532:
            if current_price <= trade.stop_loss:
                → cerrar
        """
        for pos in self.positions[:]:
            if current_price <= pos.stop_loss:
                self._close_position(pos, current_price, 'trailing_stop', now)

    def _open_position(self, ticker: str, price: float, atr: float, now: datetime):
        """Abrir posición — engine.py lines 571-601."""
        capital = db.get_virtual_capital()
        shares = calc_shares(capital, price, atr)
        if shares <= 0:
            return

        stop_distance = atr * STRATEGY['atr_multiplier']
        initial_stop = price - stop_distance

        # Enviar MKT BUY
        order_id = place_market_buy(ticker, shares)
        if order_id is None:
            return

        # Esperar fill
        fill_price = wait_for_fill(order_id, timeout=15)
        if fill_price is None:
            logger.warning(f"MKT BUY no filled — order {order_id}")
            return

        # Recalcular stop con precio real de fill
        actual_stop = fill_price - stop_distance

        # Registrar en BD
        commission = shares * STRATEGY['commission_per_share']
        trade_id = db.open_trade({
            "ticker": ticker,
            "date_entry": now.strftime("%Y-%m-%d"),
            "time_entry": now.strftime("%H:%M:%S"),
            "entry_price": fill_price,
            "shares": shares,
            "stop_loss": actual_stop,
            "ibkr_entry_id": order_id,
            "notes": f"score={self.best_score} atr={atr:.4f} stop={actual_stop:.4f}",
        })

        pos = LivePosition(trade_id, ticker, fill_price, shares, actual_stop, order_id)
        self.positions.append(pos)

        logger.info(f"POSICIÓN ABIERTA: {ticker} x{shares} @{fill_price:.4f} "
                     f"stop={actual_stop:.4f} trade_id={trade_id}")
        db.log_event("TRADE", f"Entrada: {ticker}",
                     f"shares={shares} @{fill_price:.4f} stop={actual_stop:.4f}")

    def _close_position(self, pos: LivePosition, price: float,
                        reason: str, now: datetime):
        """Cerrar posición — enviar MKT SELL y registrar en BD."""
        order_id = place_market_sell(pos.ticker, pos.shares)
        fill_price = price  # default
        if order_id is not None:
            fp = wait_for_fill(order_id, timeout=15)
            if fp is not None:
                fill_price = fp

        commission = pos.shares * STRATEGY['commission_per_share'] * 2  # entry + exit
        slippage = pos.shares * fill_price * STRATEGY['slippage_pct'] * 2

        result = db.close_trade(
            pos.trade_id, fill_price, reason,
            exit_time=now.strftime("%H:%M:%S"),
            commission=commission, slippage=slippage,
            ibkr_exit_id=order_id,
        )

        logger.info(f"POSICIÓN CERRADA: {pos.ticker} @{fill_price:.4f} "
                     f"reason={reason} pnl_net={result['pnl_net']:.2f}")
        db.log_event("TRADE", f"Salida: {pos.ticker} ({reason})",
                     f"@{fill_price:.4f} pnl={result['pnl_net']:.2f}")

        if pos in self.positions:
            self.positions.remove(pos)

    def _force_close_all(self, now: datetime):
        """Cierre forzado 15:55 ET — engine.py lines 504-512."""
        for pos in self.positions[:]:
            logger.warning(f"Cierre forzado EOD: {pos.ticker}")
            self._close_position(pos, self.aggregator.get_current_price() or pos.entry_price,
                                 'fin_de_dia', now)
        db.log_event("INFO", "Cierre forzado EOD", f"{len(self.positions)} posiciones")

    def _recover_positions(self):
        """Recuperar posiciones abiertas de BD (tras reinicio)."""
        open_trades = db.get_open_trades()
        for trade in open_trades:
            if trade['ticker'] == self.best_ticker:
                pos = LivePosition(
                    trade_id=trade['id'],
                    ticker=trade['ticker'],
                    entry_price=trade['entry_price'],
                    shares=trade['shares'],
                    initial_stop=trade['stop_loss'],
                    ibkr_order_id=trade.get('ibkr_entry_id', 0),
                )
                self.positions.append(pos)
                logger.info(f"Posición recuperada: {trade['ticker']} x{trade['shares']} "
                            f"@{trade['entry_price']}")

    def get_status(self) -> Dict:
        """Estado actual para el dashboard."""
        return {
            "running": self._running,
            "ticker": self.best_ticker,
            "score": self.best_score,
            "bars": self.aggregator.bar_count if self.aggregator else 0,
            "current_price": self.aggregator.get_current_price() if self.aggregator else None,
            "last_atr": self._last_atr,
            "positions": [{
                "trade_id": p.trade_id,
                "ticker": p.ticker,
                "entry": p.entry_price,
                "shares": p.shares,
                "stop": p.stop_loss,
                "initial_stop": p.initial_stop,
            } for p in self.positions],
        }


# Instancia global
strategy_engine = StrategyEngine()
