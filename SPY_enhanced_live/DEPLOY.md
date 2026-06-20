# SPY Enhanced Live — Despliegue

## Estructura
```
spy_enhanced_live/
├── config.py              # Port 5005, clientId 45, params validados
├── db.py                  # SQLite WAL
├── main.py                # Entry point
├── scheduler.py           # While-sleep: 07:00/09:25/09:30/15:55/16:05
├── api_server.py          # Flask :5005
└── modules/
    ├── __init__.py
    ├── connection.py      # IBKR ConnectionManager
    ├── data_manager.py    # Massive + LiveBarAggregator
    ├── execution.py       # MKT orders
    ├── indicators.py      # SMA/ATR/ADX/crossover (= engine.py)
    ├── scoring.py         # Score D-1 desde DuckDB
    └── strategy.py        # Loop intradía
```

## Requisitos
```bash
pip install flask flask-cors pytz pandas numpy duckdb massive ibapi
```

## Configuración antes de arrancar
1. Copiar `market_data.duckdb` al directorio del proyecto (o editar DUCKDB_PATH en config.py)
2. Configurar API key: `export MASSIVE_API_KEY="B4NuvKm6wV729CbWR23iUNX8X6YizuSW"`
3. Verificar que IB Gateway está corriendo en puerto 4002

## Arranque
```bash
cd /home/pep/Autoinver/spy_enhanced_live
export MASSIVE_API_KEY="tu_api_key"
python3 main.py
```

## Flujo diario
| Hora ET | Job | Descripción |
|---------|-----|-------------|
| 07:00 | download | Descarga barras 1min de ayer de Massive → DuckDB |
| 09:25 | score | Calcula score D-1 para 55 tickers, selecciona top 1 |
| 09:30 | intraday | Inicia loop: snapshot IBKR cada 5s, barra cada 60s |
| 14:30 | cutoff | No abrir nuevos trades |
| 15:55 | close | Cierre forzado + stop strategy loop |
| 16:05 | summary | Log resumen diario |

## Verificaciones pendientes en servidor
1. **Conexión IBKR**: `python3 -c "from modules.connection import conn_manager; app = conn_manager.connect(); print(app.connected)"`
2. **Descarga Massive**: `python3 -c "from modules.data_manager import download_day_from_massive; df = download_day_from_massive('AAPL', '2026-03-27'); print(len(df))"`
3. **Scoring con DuckDB real**: Ejecutar `job_compute_scores()` manualmente y verificar que selecciona un ticker razonable

## Tests ejecutados
- config.py: Todos los params verificados vs backtest engine.py
- db.py: 9 tests CRUD (capital, trades, signals, events)
- indicators.py: 7 tests (SMA, ATR, ADX, crossover, resample 15min, pipeline, ATR blocks)
- scoring.py: Cálculo manual verificado contra engine.py _score_from_rows()
- execution.py: 4 tests calc_shares (risk-limited, cap-limited, edge cases)
- strategy.py: Trailing stop (6 steps), stop trigger, signal detection, commissions
- Integración: Flujo completo datos→indicadores→scoring→strategy→P&L
