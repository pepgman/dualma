# =============================================================================
# SPY Enhanced Live — api_server.py
# Flask REST API para el dashboard.
# =============================================================================

import json
import logging
from datetime import date

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from config import API_HOST, API_PORT, PAPER_MODE, STRATEGY
import db
from modules.connection import conn_manager
from modules.strategy import strategy_engine

logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)


@app.route("/api/status")
def api_status():
    ibkr_app = conn_manager.app
    return jsonify({
        "system": "SPY Enhanced Live",
        "paper_mode": PAPER_MODE,
        "tws_connected": conn_manager.is_connected,
        "account_value": ibkr_app.account_value if ibkr_app else 0,
        "virtual_capital": db.get_virtual_capital(),
        "strategy": strategy_engine.get_status(),
        "timestamp": date.today().isoformat(),
    })


@app.route("/api/signal")
def api_signal():
    date_str = request.args.get("date", date.today().isoformat())
    signal = db.get_signal(date_str)
    if not signal:
        return jsonify({"error": f"Sin señal para {date_str}"}), 404
    if signal.get("scores_json"):
        try:
            signal["scores_json"] = json.loads(signal["scores_json"])
        except (json.JSONDecodeError, TypeError):
            pass
    return jsonify(signal)


@app.route("/api/signals/recent")
def api_signals_recent():
    n = int(request.args.get("n", 20))
    return jsonify(db.get_recent_signals(n))


@app.route("/api/trades")
def api_trades():
    n = int(request.args.get("n", 100))
    return jsonify(db.get_trade_history(n))


@app.route("/api/trades/stats")
def api_stats():
    return jsonify(db.get_stats())


@app.route("/api/positions")
def api_positions():
    return jsonify(strategy_engine.get_status())


@app.route("/api/events")
def api_events():
    n = int(request.args.get("n", 50))
    return jsonify(db.get_recent_events(n))


@app.route("/api/config")
def api_config():
    return jsonify({
        "strategy": STRATEGY,
        "paper_mode": PAPER_MODE,
    })


@app.route("/api/manual/close", methods=["POST"])
def api_manual_close():
    """Cierre manual de todas las posiciones."""
    if not strategy_engine.positions:
        return jsonify({"error": "Sin posiciones abiertas"}), 400
    import datetime as dt
    import pytz
    now = dt.datetime.now(pytz.timezone("US/Eastern"))
    for pos in strategy_engine.positions[:]:
        strategy_engine._close_position(pos,
            strategy_engine.aggregator.get_current_price() or pos.entry_price,
            'manual', now)
    return jsonify({"ok": True, "message": "Posiciones cerradas"})


@app.route("/")
def dashboard():
    return send_from_directory("dashboard", "index.html")


def start_api():
    logger.info(f"API server en {API_HOST}:{API_PORT}")
    app.run(host=API_HOST, port=API_PORT, debug=False, use_reloader=False)
