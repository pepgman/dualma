# =============================================================================
# SPY Enhanced Live — modules/execution.py
# Órdenes MKT a IBKR. Sin brackets — todo gestionado en software.
# =============================================================================

import math
import time
import logging
from typing import Optional, Dict

from ibapi.order import Order

from config import STRATEGY
from modules.connection import conn_manager, make_stock_contract
import db

logger = logging.getLogger(__name__)


def calc_shares(capital: float, price: float, atr: float) -> int:
    """
    Calcular shares — idéntico a engine.py lines 571-573.
    shares = floor(capital * risk_per_trade / stop_distance)
    Hard cap: posición ≤ 30% del capital (engine.py line 948-949).
    """
    if price <= 0 or capital <= 0 or atr <= 0:
        return 0

    stop_distance = atr * STRATEGY['atr_multiplier']
    if stop_distance <= 0:
        return 0

    risk_amount = capital * STRATEGY['risk_per_trade']
    shares = int(risk_amount / stop_distance)

    if shares <= 0:
        return 0

    # Hard cap: 30% del capital
    max_position_value = capital * STRATEGY['max_position_pct']
    max_shares_by_cap = int(max_position_value / price)
    shares = min(shares, max_shares_by_cap)

    # Verificar que el coste total no excede capital
    comm = shares * STRATEGY['commission_per_share']
    slip = shares * price * STRATEGY['slippage_pct']
    total_cost = (shares * price) + comm + slip

    if total_cost > capital:
        shares = int((capital * 0.95) / (
            price + STRATEGY['commission_per_share'] + price * STRATEGY['slippage_pct']
        ))

    logger.info(f"calc_shares: capital=${capital:.2f} price=${price:.2f} "
                f"atr={atr:.4f} stop_dist={stop_distance:.4f} → {shares} shares")
    return max(shares, 0)


def place_market_buy(ticker: str, shares: int) -> Optional[int]:
    """Enviar orden MKT BUY. Retorna orderId o None."""
    app = conn_manager.app
    if app is None or not app.connected:
        logger.error("Sin conexión TWS para MKT BUY")
        return None

    contract = make_stock_contract(ticker)
    order_id = app.get_next_order_id()

    order = Order()
    order.action = "BUY"
    order.orderType = "MKT"
    order.totalQuantity = shares
    order.tif = "DAY"
    order.transmit = True
    order.eTradeOnly = False
    order.firmQuoteOnly = False

    try:
        app.placeOrder(order_id, contract, order)
        logger.info(f"MKT BUY enviada: {ticker} x{shares} orderId={order_id}")
        db.log_event("TRADE", f"MKT BUY {ticker}", f"shares={shares} orderId={order_id}")
        return order_id
    except Exception as e:
        logger.error(f"Error MKT BUY {ticker}: {e}")
        db.log_event("ERROR", f"Error MKT BUY {ticker}", str(e))
        return None


def place_market_sell(ticker: str, shares: int) -> Optional[int]:
    """Enviar orden MKT SELL. Retorna orderId o None."""
    app = conn_manager.app
    if app is None or not app.connected:
        logger.error("Sin conexión TWS para MKT SELL")
        return None

    contract = make_stock_contract(ticker)
    order_id = app.get_next_order_id()

    order = Order()
    order.action = "SELL"
    order.orderType = "MKT"
    order.totalQuantity = shares
    order.tif = "DAY"
    order.transmit = True
    order.eTradeOnly = False
    order.firmQuoteOnly = False

    try:
        app.placeOrder(order_id, contract, order)
        logger.info(f"MKT SELL enviada: {ticker} x{shares} orderId={order_id}")
        db.log_event("TRADE", f"MKT SELL {ticker}", f"shares={shares} orderId={order_id}")
        return order_id
    except Exception as e:
        logger.error(f"Error MKT SELL {ticker}: {e}")
        db.log_event("ERROR", f"Error MKT SELL {ticker}", str(e))
        return None


def wait_for_fill(order_id: int, timeout: float = 30.0) -> Optional[float]:
    """Esperar a que una orden se ejecute. Retorna avgFillPrice o None."""
    app = conn_manager.app
    if app is None:
        return None

    deadline = time.time() + timeout
    while time.time() < deadline:
        status = app.order_statuses.get(order_id, {})
        if status.get("status") == "Filled":
            price = status.get("avgFillPrice")
            logger.info(f"Orden {order_id} filled @{price:.4f}")
            return price
        time.sleep(0.5)

    logger.warning(f"Orden {order_id} no filled en {timeout}s")
    return None
