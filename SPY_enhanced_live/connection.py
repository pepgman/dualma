# =============================================================================
# SPY Enhanced Live — modules/connection.py
# IBKR connection manager with auto-reconnect.
# Same pattern as autoinver_live v1.4 connection.py.
# =============================================================================

import time
import logging
import threading
from typing import Optional, Callable

from ibapi.client import EClient
from ibapi.wrapper import EWrapper
from ibapi.contract import Contract
from ibapi.order import Order

from config import (TWS_HOST, TWS_PORT, TWS_CLIENT_ID,
                    RECONNECT_DELAY_BASE, RECONNECT_DELAY_MAX,
                    RECONNECT_MAX_RETRIES)
import db

logger = logging.getLogger(__name__)


class IBKRApp(EWrapper, EClient):
    def __init__(self):
        EWrapper.__init__(self)
        EClient.__init__(self, self)
        self.connected = False
        self.next_order_id = None
        self._order_id_event = threading.Event()
        self._callbacks = {}
        self._lock = threading.Lock()
        self.order_statuses = {}
        self.positions = {}
        self.account_value = 0.0
        # Market data snapshots
        self._snapshot_data = {}
        self._snapshot_events = {}

    # ── EWrapper callbacks ────────────────────────────────────────────

    def nextValidId(self, orderId):
        logger.info(f"TWS conectado. orderId={orderId}")
        self.next_order_id = orderId
        self.connected = True
        self._order_id_event.set()
        db.set_state("tws_connected", "true")
        db.log_event("INFO", "TWS conectado", f"orderId={orderId}")

    def connectionClosed(self):
        logger.warning("Conexión TWS cerrada")
        self.connected = False
        db.set_state("tws_connected", "false")
        db.log_event("WARNING", "Conexión TWS cerrada")
        self._fire("on_disconnected")

    def error(self, reqId, errorCode, errorString, advancedOrderRejectJson=""):
        informational = {2104, 2106, 2158, 2119, 2103, 2105}
        if errorCode in informational:
            logger.debug(f"TWS info [{errorCode}]: {errorString}")
            return
        level = "WARNING" if errorCode < 2000 else "ERROR"
        msg = f"TWS error reqId={reqId} code={errorCode}: {errorString}"
        if level == "WARNING":
            logger.warning(msg)
        else:
            logger.error(msg)
        db.log_event(level, f"TWS error {errorCode}", msg)

    def orderStatus(self, orderId, status, filled, remaining, avgFillPrice,
                    permId, parentId, lastFillPrice, clientId, whyHeld, mktCapPrice):
        logger.info(f"Orden {orderId}: {status} filled={filled} @{avgFillPrice:.4f}")
        self.order_statuses[orderId] = {
            "status": status, "filled": filled,
            "avgFillPrice": avgFillPrice, "remaining": remaining,
        }
        self._fire("on_order_status", orderId, status, filled, avgFillPrice)

    def execDetails(self, reqId, contract, execution):
        logger.info(f"Ejecución: {contract.symbol} {execution.shares}@{execution.price} "
                     f"side={execution.side} orderId={execution.orderId}")
        db.log_event("TRADE", f"Ejecución {contract.symbol}",
                     f"shares={execution.shares} price={execution.price} "
                     f"side={execution.side} orderId={execution.orderId}")
        self._fire("on_execution", contract, execution)

    def updateAccountValue(self, key, val, currency, accountName):
        if key == "NetLiquidation" and currency in ("USD", "EUR", "BASE"):
            try:
                v = float(val)
                if v > 0:
                    self.account_value = v
            except ValueError:
                pass

    def updatePortfolio(self, contract, position, marketPrice, marketValue,
                        averageCost, unrealizedPNL, realizedPNL, accountName):
        if position != 0:
            self.positions[contract.symbol] = {
                "position": position, "marketPrice": marketPrice,
                "avgCost": averageCost, "unrealizedPNL": unrealizedPNL,
            }
        elif contract.symbol in self.positions:
            del self.positions[contract.symbol]

    # ── Market data snapshot ──────────────────────────────────────────

    def tickPrice(self, reqId, tickType, price, attrib):
        # tickType 4 = LAST price
        if tickType == 4 and price > 0:
            self._snapshot_data[reqId] = price
            if reqId in self._snapshot_events:
                self._snapshot_events[reqId].set()

    def tickSnapshotEnd(self, reqId):
        if reqId in self._snapshot_events:
            self._snapshot_events[reqId].set()

    def get_snapshot_price(self, ticker: str, timeout: float = 10.0) -> Optional[float]:
        """Request market data snapshot, return last price."""
        contract = make_stock_contract(ticker)
        req_id = self.get_next_order_id()
        event = threading.Event()
        self._snapshot_events[req_id] = event
        self._snapshot_data[req_id] = None

        self.reqMktData(req_id, contract, "", True, False, [])
        event.wait(timeout=timeout)

        price = self._snapshot_data.pop(req_id, None)
        self._snapshot_events.pop(req_id, None)
        return price

    # ── Helpers ────────────────────────────────────────────────────────

    def get_next_order_id(self) -> int:
        with self._lock:
            oid = self.next_order_id
            self.next_order_id += 1
            return oid

    def wait_for_connection(self, timeout: float = 15.0) -> bool:
        return self._order_id_event.wait(timeout=timeout)

    def register_callback(self, event: str, fn: Callable):
        self._callbacks.setdefault(event, []).append(fn)

    def _fire(self, event: str, *args, **kwargs):
        for fn in self._callbacks.get(event, []):
            try:
                fn(*args, **kwargs)
            except Exception as e:
                logger.error(f"Error en callback {event}: {e}")


def make_stock_contract(ticker: str, currency: str = "USD") -> Contract:
    PRIMARY_EXCH = {
        'COIN': 'NASDAQ', 'PLTR': 'NASDAQ', 'RIVN': 'NASDAQ',
        'SOFI': 'NASDAQ', 'ROKU': 'NASDAQ', 'DKNG': 'NASDAQ',
        'ARM': 'NASDAQ', 'SMCI': 'NASDAQ',
        'SHOP': 'NYSE', 'UBER': 'NYSE', 'CRM': 'NYSE', 'SNAP': 'NYSE',
    }
    contract = Contract()
    contract.symbol = ticker
    contract.secType = "STK"
    contract.exchange = "SMART"
    contract.currency = currency
    if ticker in PRIMARY_EXCH:
        contract.primaryExch = PRIMARY_EXCH[ticker]
    return contract


class ConnectionManager:
    def __init__(self):
        self.app: Optional[IBKRApp] = None
        self._reconnect_thread = None
        self._stop_event = threading.Event()
        self._retry_count = 0

    def connect(self) -> Optional[IBKRApp]:
        self._stop_event.clear()
        return self._do_connect()

    def _do_connect(self) -> Optional[IBKRApp]:
        self.app = IBKRApp()
        self.app.register_callback("on_disconnected", self._handle_disconnect)
        try:
            logger.info(f"Conectando a TWS {TWS_HOST}:{TWS_PORT} clientId={TWS_CLIENT_ID}")
            self.app.connect(TWS_HOST, TWS_PORT, TWS_CLIENT_ID)
            msg_thread = threading.Thread(
                target=self.app.run, name="IBKRMsgThread", daemon=True
            )
            msg_thread.start()
            if not self.app.wait_for_connection(timeout=20):
                logger.error("Timeout esperando TWS")
                self.app.disconnect()
                return None
            self._retry_count = 0
            from config import TWS_ACCOUNT_ID
            self.app.reqAccountUpdates(True, TWS_ACCOUNT_ID)
            return self.app
        except Exception as e:
            logger.error(f"Error conectando a TWS: {e}")
            return None

    def _handle_disconnect(self):
        if self._stop_event.is_set():
            return
        if self._reconnect_thread and self._reconnect_thread.is_alive():
            return
        self._reconnect_thread = threading.Thread(
            target=self._reconnect_loop, name="IBKRReconnect", daemon=True
        )
        self._reconnect_thread.start()

    def _reconnect_loop(self):
        while not self._stop_event.is_set():
            self._retry_count += 1
            if self._retry_count > RECONNECT_MAX_RETRIES:
                logger.critical(f"Max reintentos ({RECONNECT_MAX_RETRIES})")
                break
            delay = min(RECONNECT_DELAY_BASE * (2 ** (self._retry_count - 1)),
                        RECONNECT_DELAY_MAX)
            logger.info(f"Reconexión intento {self._retry_count} en {delay}s")
            time.sleep(delay)
            if self._do_connect() is not None:
                logger.info("Reconexión exitosa")
                break

    def disconnect(self):
        self._stop_event.set()
        if self.app and self.app.isConnected():
            from config import TWS_ACCOUNT_ID
            self.app.reqAccountUpdates(False, TWS_ACCOUNT_ID)
            self.app.disconnect()
        logger.info("Desconectado de TWS")

    @property
    def is_connected(self) -> bool:
        return self.app is not None and self.app.connected


conn_manager = ConnectionManager()
