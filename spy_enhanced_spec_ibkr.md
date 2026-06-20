# SPY Enhanced — Especificación para Implementación Live con IBKR

## 1. Resumen Ejecutivo

Estrategia de trading algorítmico intradía que combina tres capas:

1. **Base SPY**: 100% del capital invertido en el ETF SPY siempre
2. **Momentum intradía**: Cuando hay señal, vende parte del SPY para operar acciones del S&P 500 con momentum, y recompra SPY al cerrar el trade
3. **Protección**: Opcionalmente, vende todo el SPY cuando las SMAs diarias indican mercado bajista

**Resultados de backtest verificados (5 años, 2021-2026):**

| Configuración | Retorno | CAGR | Max DD | Sharpe | Trades |
|---|---|---|---|---|---|
| SPY Enhanced + protección 50/200 | 112.68% | 16.40% | 19.5% | 1.16 | 103 |
| Momentum solo (3% riesgo) | 90.55% | 13.85% | 2.4% | 2.52 | 266 |
| SPY Buy & Hold | 64.63% | ~10.5% | ~25% | ~0.6 | 0 |

**NOTA**: No tenemos backtest de SPY Enhanced SIN protección en 5 años. Solo datos parciales: 2022 (-11.85%), 2023 (+29.23%), último año (+22.55%).

---

## 2. Base de Datos

**DuckDB** ubicada en `C:\OBR\data\market_data.duckdb`

### Tablas relevantes:

**prices_1min** (236M filas)
- ticker VARCHAR, ts TIMESTAMP, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, volume BIGINT, vwap DOUBLE, num_trades INTEGER
- 500 tickers del S&P 500, desde abril 2021
- Incluye pre/post market (filtrar a 09:30-16:00)
- Barras con huecos (solo minutos con actividad)

**prices_daily** (134K filas)
- ticker VARCHAR, date DATE, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, volume BIGINT, vwap DOUBLE
- Usado para la protección SPY (SMAs diarias)

**universe** (50 filas)
- ticker VARCHAR, in_top50 BOOLEAN, avg_daily_volume, avg_atr_pct, etc.
- Top 50 tickers por liquidez/volumen — usado como pool de selección

---

## 3. Arquitectura del Sistema

### Archivos actuales (backtest):

```
C:\dualma\
├── config.py          → Parámetros y constantes
├── engine.py          → Motor de backtest momentum (Single/Multi Ticker)
├── engine_spy.py      → Motor SPY Enhanced (SPY base + momentum + protección)
├── optimizer.py       → Grid search de parámetros
├── dashboard.py       → Streamlit UI
└── test_engine.py     → Tests básicos
```

### Para implementación live con IBKR se necesita:

```
├── live_engine.py     → Motor en tiempo real (conecta con IBKR API)
├── order_manager.py   → Gestión de órdenes (enviar, cancelar, tracking)
├── position_manager.py→ Tracking de posiciones SPY + momentum
├── data_feed.py       → Datos en tiempo real de IBKR
├── risk_manager.py    → Verificaciones de riesgo pre-trade
└── logger.py          → Logging de todas las operaciones
```

---

## 4. Lógica de la Estrategia

### 4.1 Estado por defecto

100% del capital invertido en SPY (shares reales del ETF).

### 4.2 Selección de ticker (diaria)

Cada día, calcular score compuesto para los 50 tickers del universe:

```
Score = (ADX_normalizado × 0.4) + (Volumen_relativo × 0.3) + (Momentum_separación_SMAs × 0.3)
```

Seleccionar el ticker con mayor score como candidato del día.

### 4.3 Señales de entrada LONG (intradía, datos 1 minuto)

TODAS las condiciones deben cumplirse simultáneamente:

1. **SMA rápida (90 barras) cruza por encima de SMA lenta (300 barras)**
2. **Volumen actual > Media volumen (20 barras) × 1.2**
3. **ADX (14 barras) > 20**
4. **ATR (14 barras, calculado en timeframe de 15 minutos) > 0**

### 4.4 Ejecución de entrada

Cuando hay señal:

1. Calcular position sizing:
   - `stop_distance = ATR_15min × 2.5`
   - `risk_amount = valor_total_portfolio × 0.03` (3% de riesgo)
   - `shares = floor(risk_amount / stop_distance)`
   - Hard cap: posición no puede superar 30% del capital
2. Vender las shares necesarias de SPY para financiar el trade
3. Comprar el ticker con las shares calculadas
4. Establecer trailing stop a `entry_price - stop_distance`

### 4.5 Señales de salida

La primera que ocurra:

1. **Trailing stop**: precio cae por debajo del stop (que solo sube, nunca baja)
2. **Cruce bajista**: SMA rápida cruza por debajo de SMA lenta
3. **Fin de día**: cierre forzado a las 15:55 (5 min antes del cierre del mercado)

### 4.6 Al cerrar un trade de momentum

1. Vender el ticker
2. **Si estamos en modo SPY (protección OK)**: recomprar SPY con los proceeds
3. **Si estamos en modo cash (protección activa)**: mantener proceeds en cash

### 4.7 Protección SPY (opcional, activable)

Evaluada una vez al día al cierre, usando datos diarios del SPY:

- **SMA 50 diaria > SMA 200 diaria** → Estar en SPY (comprar si no tenemos)
- **SMA 50 diaria < SMA 200 diaria** → Salir a cash (vender todo el SPY)

El momentum opera SIEMPRE, independientemente de la protección.

**Importante**: La SMA 200 necesita 400 días de lookback para estar calculada desde el primer día.

---

## 5. Parámetros Optimizados

### Momentum (optimizados con walk-forward en 2024-2025, validados en 2021-2024):

| Parámetro | Valor | Descripción |
|---|---|---|
| fast_period | 90 | SMA rápida (barras de 1 min) ≈ 1.5 horas |
| slow_period | 300 | SMA lenta (barras de 1 min) ≈ 5 horas |
| atr_period | 14 | Periodo ATR (calculado en timeframe 15 min) |
| atr_multiplier | 2.5 | Distancia del trailing stop = ATR × 2.5 |
| adx_period | 14 | Periodo ADX |
| adx_threshold | 20 | ADX mínimo para confirmar tendencia |
| vol_period | 20 | Periodo para media de volumen |
| vol_multiplier | 1.2 | Volumen debe ser > media × 1.2 |
| risk_per_trade | 0.03 | 3% del capital total por operación |
| max_positions | 5 | Máximo posiciones momentum simultáneas |

### Protección SPY:

| Parámetro | Valor | Descripción |
|---|---|---|
| spy_fast_sma | 50 | SMA rápida diaria del SPY |
| spy_slow_sma | 200 | SMA lenta diaria del SPY |

### Costes simulados en backtest:

| Coste | Valor |
|---|---|
| Comisión | $0.005 por acción |
| Slippage | 0.05% del precio |

---

## 6. Cálculo del ATR en Timeframe de 15 Minutos

El ATR NO se calcula sobre barras de 1 minuto (demasiado pequeño, stops irrealistas). Se resamplea a 15 minutos:

```python
# 1. Agrupar barras de 1 min en bloques de 15 min
df_15 = df.resample('15min').agg({
    'open': 'first', 'high': 'max', 'low': 'min',
    'close': 'last', 'volume': 'sum'
})

# 2. Calcular ATR sobre las barras de 15 min
atr_15m = ATR(df_15.high, df_15.low, df_15.close, period=14)

# 3. Mapear de vuelta a cada barra de 1 min (forward fill)
df['atr'] = merge con df_15 por bloque de 15min, ffill
```

Esto fue un cambio crítico: con ATR de 1 minuto, los stops eran ~$0.44 y saltaban constantemente. Con ATR de 15 minutos, los stops son ~$2-5, realistas para el movimiento intradía.

---

## 7. Datos Intradiarios — Particularidades

- **Solo barras con actividad**: no hay barra para cada minuto. Si no hubo trades en un minuto, no hay registro
- **No rellenar huecos**: los indicadores se calculan sobre barras reales existentes
- **Horario**: filtrar estrictamente 09:30 - 16:00 (pre/post market tienen datos pero no se usan)
- **Cierre forzado a las 15:55**: 5 minutos antes del cierre real para asegurar ejecución

---

## 8. Gestión de Capital — Flujo Detallado

### Inicio del día:
```
Estado: X shares de SPY + Y cash residual
Valor total = X × precio_SPY + Y
```

### Protección (si activada):
```
Si señal bajista (SMA50 < SMA200 del día anterior):
    Vender todas las shares de SPY → todo a cash
    in_spy = False

Si señal alcista (SMA50 > SMA200 del día anterior):
    Comprar SPY con todo el cash → X shares + residuo
    in_spy = True
```

### Trade de momentum:
```
1. Calcular shares necesarias y coste total
2. Si coste > cash disponible Y tenemos SPY:
   - Vender las shares de SPY necesarias
   - cash += shares_vendidas × precio_SPY
3. Comprar ticker de momentum
4. cash -= coste_total
```

### Cierre de trade de momentum:
```
1. Vender ticker → proceeds = shares × exit_price - comisiones
2. Si in_spy == True:
   - Recomprar SPY: new_shares = floor(proceeds / precio_SPY)
   - spy_shares += new_shares
   - cash += proceeds - (new_shares × precio_SPY)
3. Si in_spy == False:
   - cash += proceeds (NO recomprar SPY)
```

### Fin del día (15:55):
```
Cerrar TODAS las posiciones de momentum (intradía puro)
Recomprar SPY con proceeds (si in_spy == True)
Estado final: X' shares de SPY + Y' cash
```

---

## 9. Resultados de Backtest Verificados

### Por año (SPY Enhanced + protección 50/200, 3% riesgo):

| Año | Retorno | SPY B&H | Alpha | Max DD | Trades |
|---|---|---|---|---|---|
| 2022 | -0.79% | -19.77% | +18.98% | 12.9% | 14 |
| 2023 | +21.07% | +23.34% | -2.27% | 9.0% | 27 |

### Acumulado 5 años (2021-2026):

| Métrica | Valor |
|---|---|
| Capital final | $21,267.73 |
| Retorno total | 112.68% |
| CAGR | 16.40% |
| Max Drawdown | 19.5% |
| Sharpe Ratio | 1.16 |
| Profit Factor | 3.72 |
| Win Rate | 60.2% |
| Total Trades | 103 |
| Días en SPY | 1054 (78.5%) |
| Días en Cash | 289 (21.5%) |
| SPY Buy & Hold | 64.63% |
| Alpha total | +48.05% |

### Momentum solo (para referencia):

| Config | Retorno 5Y | CAGR | Max DD | Sharpe |
|---|---|---|---|---|
| Single Ticker 1% | 65.76% | 10.70% | 6.5% | 1.60 |
| Single Ticker 3% | 195.53% | 24.37% | 5.8% | 1.77 |
| Multi Top 3 3% | 90.55% | 13.85% | 2.4% | 2.52 |

**NOTA**: No tenemos backtest de SPY Enhanced SIN protección en 5 años completos. Solo datos parciales por año.

---

## 10. Walk-Forward Validation

Optimización realizada en 2024-04-01 → 2025-03-31 (1 año):
- Mejores parámetros: SMA 90/300, ATR ×2.5
- Retorno optimización: 26.63%, Sharpe 2.15, Win Rate 70%

Validación en 2021-04-01 → 2024-03-31 (3 años no vistos):
- Retorno: 41.03%, Sharpe 1.82, Win Rate 60.7%, Profit Factor 3.81, Max DD 2.0%

**Conclusión**: No hay overfitting. Los parámetros funcionan en periodos no vistos.

---

## 11. Expectativas Realistas para Trading Live

- Esperar **40-60% del rendimiento del backtest** en trading real
- Factores que reducirán el rendimiento: slippage real mayor, latencia, spreads bid-ask, psicología
- El Sharpe y Profit Factor dan margen para deterioro y seguir siendo rentable
- **El max drawdown de 19.5% es real y puede ocurrir** — prepararse mentalmente

---

## 11b. Problemas Potenciales del Algoritmo en Live

Los siguientes problemas se identificaron al revisar la lógica del backtest vs implementación real. Deben tenerse en cuenta al implementar.

**1. Reconciliación al arranque**: Si el sistema se reinicia a mitad del día, podría intentar recomprar SPY sin verificar que ya tiene shares. Necesita reconciliación al arranque verificando posiciones reales en IBKR.

**2. Cash residual acumulado**: Al vender 1 share de SPY ($580) para un trade de $500, sobran $80 en cash. Con muchos trades se acumula cash sin invertir. No es grave pero reduce eficiencia.

**3. Correlación en caídas**: Con 5 trades de momentum simultáneos en tickers del S&P 500, una caída general del mercado afecta a todos a la vez. Los 5 trades pueden perder simultáneamente. Considerar limitar posiciones simultáneas en días de alta volatilidad.

**4. Scoring estático**: El score elige el mejor ticker una vez al día. Las condiciones cambian intradía. En live, considerar recalcular el score periódicamente.

**5. Protección SMA 50/200 lenta**: En un crash rápido (tipo marzo 2020, -30% en 3 semanas), la SMA 50 no cruzaría la SMA 200 hasta haber perdido un 15-20%. La protección no protege contra caídas rápidas.

**6. Precio diario vs precio intradía**: El backtest valora SPY al precio de cierre diario. En live, el precio cambia cada segundo. Las compras/ventas reales serán a precios intradía diferentes.

**7. Datos con huecos vs datos continuos**: El backtest usó datos de 1 minuto con barras faltantes (minutos sin actividad). En live, IBKR proporciona datos cada segundo. Los indicadores se comportarán diferente — las SMAs serán más suaves en live.

**8. ATR sin datos al inicio del día**: El ATR de 15 minutos necesita 14 barras de 15 minutos (3.5 horas) para calcularse. Hasta ~12:45 ET no habrá ATR válido para el día actual. El backtest evita esto cargando datos de días previos — en live hay que hacer lo mismo (cargar historia al arrancar).

**9. SMAs necesitan historia previa**: La SMA de 300 barras necesita 5 horas de datos. En live, cargar datos históricos de días previos al arrancar para que las SMAs estén calculadas desde la primera barra del día.

**10. Trades de última hora**: Trades abiertos después de las 14:30 tienen menos de 1.5 horas para desarrollarse antes del cierre forzado a las 15:55. Muchos se cerrarán con PnL mínimo o negativo.

**11. Position sizing crece con el portfolio**: El riesgo del 3% se calcula sobre el valor total (cash + SPY). Si el SPY sube un 20%, las posiciones de momentum crecen proporcionalmente. Amplifica ganancias pero también pérdidas.

**12. Slippage real en momentos de volatilidad**: El backtest simula 0.05% de slippage. En momentos de alta volatilidad (que son exactamente cuando el momentum genera señales), el slippage real puede ser mucho mayor.

### Recomendación: Hora límite de apertura de trades (cutoff time)

**No abrir trades nuevos de momentum después de las 14:30 ET.**

Razón: el cierre forzado es a las 15:55. Un trade abierto a las 15:30 solo tiene 25 minutos para desarrollarse — insuficiente para que una tendencia intradía se materialice. En el backtest, varios trades con `exit_reason = "fin_de_dia"` tenían PnL mínimo o negativo por falta de tiempo.

Con cutoff a las 14:30, cada trade tiene al mínimo 1.5 horas para desarrollarse, lo que es consistente con las ventanas de las SMAs (90 barras = 1.5 horas, 300 barras = 5 horas).

Este parámetro debería ser configurable en el dashboard:
```python
MOMENTUM_CUTOFF_ET = "14:30"  # No abrir trades después de esta hora
```

---

## 12. Consideraciones para IBKR

### Requisitos:
- Cuenta con margen para operar SPY + acciones individuales
- Acceso a datos de mercado en tiempo real (nivel 1 mínimo)
- API TWS o IB Gateway habilitada
- Python con `ib_insync` o `ibapi`

### Horario de operación:
- Pre-market: NO operar
- 09:30 - 15:55: operación activa
- 15:55 - 16:00: cierre forzado de momentum
- Post-market: NO operar

### Tipos de órdenes sugeridas:
- **Entrada momentum**: Limit order al precio actual (no market order para evitar slippage)
- **Trailing stop**: Trailing stop order nativa de IBKR (no simular en código)
- **Compra/venta SPY**: Market order (SPY tiene spread mínimo por alta liquidez)
- **Cierre fin de día**: Market order a las 15:55

### Riesgos operativos:
- Desconexión de la API durante un trade abierto
- Rechazo de órdenes por falta de margen
- Datos de mercado con retraso
- La protección SPY necesita datos diarios al cierre del día anterior

---

## 13. Disclaimer

Este documento describe una estrategia de trading algorítmico basada en backtesting histórico. Los resultados pasados NO garantizan resultados futuros. Operar con dinero real conlleva riesgo de pérdida significativa del capital. Esta estrategia no constituye asesoramiento financiero.

---

## 14. Código de Referencia — AutoInver Live (Reversión a la Media)

Ya existe un sistema live funcionando con IBKR en cuenta paper llamado **AutoInver Live**. Es una estrategia de reversión a la media con RSI. Los archivos de referencia se adjuntan a esta especificación. A continuación se documenta la arquitectura y lecciones aprendidas para no repetir errores.

### 14.1 Arquitectura de AutoInver Live

```
autoinver_live/
├── main.py              → Punto de entrada: arranca scheduler + API server
├── config.py            → Parámetros globales (puertos, universo, TP/SL, filtros)
├── db.py                → SQLite: schema, CRUD signals/orders/trades/state/events
├── scheduler.py         → Cron jobs con while-sleep loop (US/Eastern timezone)
├── api_server.py        → Flask REST API para dashboard
├── requirements.txt     → Dependencias
└── modules/
    ├── connection.py    → IBKRApp (EWrapper+EClient), ConnectionManager con reconexión
    ├── signal.py        → RSI Wilder, score compuesto, ranking de tickers
    ├── filters.py       → Filtros: SPY MA200, earnings, volumen, posición abierta, capital
    ├── execution.py     → Órdenes MOC + bracket OCA (LMT TP + STP SL)
    └── risk.py          → Límites diarios, semanales, pérdidas consecutivas
```

### 14.2 Conexión IBKR — Patrones que Funcionan

**IBKRApp** extiende EWrapper + EClient en una sola clase:
- `nextValidId()` confirma conexión y proporciona primer orderId
- `wait_for_connection(timeout=20)` con `threading.Event`
- `get_next_order_id()` thread-safe con `threading.Lock`
- `get_historical_data()` sincrónico: envía request, bloquea con Event, retorna datos
- `order_statuses` dict para tracking de estado de órdenes
- `positions` dict actualizado por `updatePortfolio()`
- `account_value` actualizado por `updateAccountValue(key="NetLiquidation")`

**ConnectionManager** (singleton global):
- Reconexión automática con backoff exponencial (base=5s, max=120s, max_retries=20)
- Handler `on_disconnected` que lanza hilo de reconexión
- `reqAccountUpdates(True, account_id)` al conectar para recibir posiciones y capital
- Instancia global: `from modules.connection import conn_manager`

**Configuración de conexión**:
```python
PAPER_MODE = True
TWS_PORT = 4002 if PAPER_MODE else 7496  # IB Gateway
TWS_HOST = "127.0.0.1"
TWS_CLIENT_ID = 42
TWS_ACCOUNT_ID = "DUP444808"  # Cambiar por el tuyo
```

**Contratos de acciones**:
```python
def make_stock_contract(ticker, currency="USD"):
    contract = Contract()
    contract.symbol = ticker
    contract.secType = "STK"
    contract.exchange = "SMART"
    contract.currency = currency
    # Algunos tickers necesitan primaryExch para evitar errores de routing
    PRIMARY_EXCH = {'COIN': 'NASDAQ', 'SMCI': 'NASDAQ', 'CRM': 'NYSE', ...}
    if ticker in PRIMARY_EXCH:
        contract.primaryExch = PRIMARY_EXCH[ticker]
    return contract
```

### 14.3 Scheduler — Patrón While-Sleep

No usa APScheduler como dependencia activa. Usa un bucle while-sleep que comprueba cada 15 segundos si hay un job que ejecutar. Zona horaria US/Eastern.

```python
JOBS = [
    {"id": "signal",     "hour": 15, "min": 50, "fn": job_calculate_signal},
    {"id": "order",      "hour": 15, "min": 55, "fn": job_place_order},
    {"id": "fill_check", "hour": 16, "min": 5,  "fn": job_check_fill},
    {"id": "morning",    "hour": 9,  "min": 35, "fn": job_morning_check},
    {"id": "eod_close",  "hour": 15, "min": 55, "fn": job_eod_close},
]

# Cada job se ejecuta una vez al día (tracking con last_run dict)
# Solo días laborables (weekday < 5)
```

**Para SPY Enhanced, los jobs necesarios serían**:
- 09:25 ET: Comprar SPY al open (si protección dice OK y no tenemos SPY)
- 09:35 ET: Calcular scores de momentum para el día
- Intradía: Monitor continuo de señales de momentum (cada minuto)
- 15:55 ET: Cerrar todas las posiciones de momentum
- 16:05 ET: Verificar ejecuciones y reconciliar
- Al cierre: Evaluar señal de protección para mañana

### 14.4 Base de Datos SQLite — Schema de Referencia

Tablas que ya existen y se pueden reutilizar o adaptar:

- **signals**: señal diaria con ticker, RSI/score, filtros, precios TP/SL
- **orders**: órdenes enviadas a IBKR con orderId, status, precios
- **trades**: trades completos con entrada, salida, PnL, tipo de salida
- **system_state**: clave-valor para estado persistente (capital virtual, flags)
- **event_log**: log de eventos importantes con nivel y timestamp

**Patrones importantes**:
- `PRAGMA journal_mode=WAL` para escritura concurrente
- `sqlite3.Row` para resultados como dicts
- Context manager `get_db()` con commit/rollback automático
- Capital virtual con compounding: `get_virtual_capital()` / `update_virtual_capital(pnl)`

### 14.5 Ejecución de Órdenes — Patrones que Funcionan

**Bracket MOC (Market On Close)**:
1. Orden parent MOC BUY con `transmit=False`
2. Orden LMT SELL (TP) con `parentId`, grupo OCA, `transmit=False`
3. Orden STP SELL (SL) con `parentId`, mismo grupo OCA, `transmit=True` (envía todo)

**Grupo OCA**: `AUTOINVER_{date}_{ticker}` — garantiza que TP y SL se cancelen mutuamente.

**Para SPY Enhanced, las órdenes serán diferentes**:
- SPY: Market orders (alta liquidez, spread mínimo)
- Momentum: Limit orders para entrada, trailing stop nativo de IBKR para salida
- NO usar MOC para momentum — los trades son intradía y se cierran antes del cierre

### 14.6 Gestión de Riesgo — Patrones Existentes

- `MAX_DAILY_LOSS_PCT = 3.0` → detiene operativa si se excede
- `MAX_WEEKLY_LOSS_PCT = 6.0` → detiene operativa
- `MAX_CONSECUTIVE_LOSSES = 5` → alerta (no detiene)
- Estado `risk_halted` persistido en BD (sobrevive reinicios)
- `reset_risk_halt()` requiere acción manual del usuario

### 14.7 Filtros Existentes

- **SPY MA200**: desactivado (perjudicaba rentabilidad en reversión a la media)
- **Earnings**: no operar día antes/después
- **Volumen mínimo**: desactivado en paper (volúmenes reducidos)
- **Sin posición abierta**: máximo 1 posición simultánea
- **Capital mínimo**: $1,000 mínimo para operar

### 14.8 API REST para Dashboard

Flask server en puerto 5000 con endpoints:
- `GET /api/status` — estado general del sistema
- `GET /api/signal` — señal del día
- `GET /api/position` — posición abierta actual
- `GET /api/trades` — historial de trades
- `GET /api/risk` — estado de riesgo
- `POST /api/risk/reset` — reiniciar halt de riesgo
- `POST /api/manual/close` — cierre manual de posición

---

## 15. Lecciones Aprendidas y Errores a Evitar

### 15.1 Errores del Backtest que NO deben llegar al Live

1. **Position sizing con multiplicadores incorrectos**: En el multi-ticker, el riesgo se multiplicaba por num_tickers causando posiciones 3× más grandes de lo deseado. Verificar siempre que `riesgo_real = shares × stop_distance ≈ capital × risk_per_trade`.

2. **ATR en timeframe incorrecto**: Con datos de 1 minuto, el ATR era ~$0.17 generando stops de $0.44 que saltaban constantemente. El ATR debe calcularse en barras de 15 minutos para stops realistas ($2-5).

3. **Recompra de SPY cuando no se debe**: Al cerrar trades de momentum, los proceeds se reinvertían automáticamente en SPY aunque la protección dijera "cash". Verificar siempre el estado `in_spy` antes de recomprar.

4. **Lookback insuficiente para SMAs largas**: La SMA 200 diaria necesita 400 días de datos previos. Sin suficiente lookback, la SMA es NaN y la estrategia no opera.

5. **Datos inventados en reportes**: Nunca asumir datos que no se han medido. Si no se ha ejecutado un test, decirlo explícitamente.

### 15.2 Recomendaciones para la Implementación Live

1. **Empezar en PAPER siempre**: Usar puerto 4002 (IB Gateway paper). No pasar a real hasta tener al menos 1 mes de paper trading sin errores.

2. **Reconciliación al arranque**: Al iniciar el sistema, verificar posiciones reales en IBKR vs estado en BD. Ya implementado en `reconcile_on_startup()`.

3. **Logging exhaustivo**: Cada orden, cada ejecución, cada cálculo debe quedar en `event_log`. Es imprescindible para depurar problemas post-facto.

4. **Capital virtual vs real**: El backtest usa capital virtual. En live, el capital real viene de `app.account_value` (NetLiquidation). Usar siempre el real para position sizing.

5. **Trailing stop nativo de IBKR**: No simular el trailing stop en código. IBKR tiene trailing stop orders nativas que se ejecutan en sus servidores — más rápidas y fiables.

6. **SPY como ETF real**: SPY se puede comprar/vender sin restricciones en IBKR. No necesita primaryExch. Spread muy bajo (~$0.01). Market orders son aceptables para SPY.

7. **Datos intradía de 1 minuto**: IBKR proporciona datos históricos intradía con `bar_size="1 min"`. Para el momentum intradía, se pueden usar los datos de IBKR directamente en vez de la base de datos DuckDB (que es para backtesting).

8. **Horario de operación estricto**: Solo 09:30-15:55 ET. Usar `pytz.timezone("US/Eastern")` para todas las comparaciones horarias.

9. **IBC (Interactive Brokers Controller)**: Se usa para mantener IB Gateway corriendo, reconectar automáticamente y pasar el popup de confirmación diario. Ya configurado en el entorno actual.

10. **Thread safety**: La API de IBKR usa callbacks en hilos separados. Usar `threading.Lock` para acceso a datos compartidos (next_order_id, positions, etc.).

### 15.3 Diferencias Clave entre AutoInver (Reversión) y SPY Enhanced (Momentum)

| Aspecto | AutoInver (Reversión) | SPY Enhanced (Momentum) |
|---|---|---|
| Frecuencia | 1 trade/día al cierre (MOC) | Múltiples trades intradía |
| Datos | Diarios | 1 minuto intradía |
| Duración trade | 1-2 días (D → D+1) | Minutos a horas (mismo día) |
| Órdenes | MOC + bracket OCA | Limit entry + trailing stop |
| Posiciones simultáneas | 1 | Hasta 5 momentum + SPY base |
| SPY | No lo usa | Es la base del portfolio |
| Capital | 100% en 1 acción | SPY base + parte para momentum |
| Scheduler | 4-5 jobs diarios | Monitor continuo intradía |

### 15.4 Arquitectura Sugerida para SPY Enhanced Live

```
spy_enhanced_live/
├── main.py                → Arranque: TWS + scheduler + API
├── config.py              → Parámetros (reutilizar patrón de AutoInver)
├── db.py                  → SQLite adaptado (añadir tabla spy_positions)
├── scheduler.py           → Jobs diarios + loop intradía de momentum
├── api_server.py          → Flask API para dashboard
└── modules/
    ├── connection.py      → REUTILIZAR de AutoInver (funciona bien)
    ├── spy_manager.py     → Compra/venta SPY, protección SMA
    ├── momentum.py        → Señales intradía, scoring, indicadores
    ├── execution.py       → Órdenes: market (SPY) + limit/trailing (momentum)
    ├── risk.py            → REUTILIZAR + adaptar límites
    └── data_feed.py       → Datos intradía 1min desde IBKR (no DuckDB)
```

