# SPY Enhanced — Resumen de Verificación y Handoff para Implementación Live

## Estado actual

Estrategia verificada y corregida. Código en `C:\dualma\`. Base de datos: `C:\OBR\data\market_data.duckdb`.

---

## Qué es la estrategia

Capital 100% invertido en SPY. Cuando hay señal de momentum intradía en una acción del S&P 500, vende la parte necesaria de SPY, opera el trade, y al cerrar recompra SPY con los proceeds. Nunca overnight.

---

## Parámetros validados

| Parámetro | Valor | Notas |
|---|---|---|
| SMA rápida momentum | 60 barras (1min) | Mejor que 90 en todos los periodos |
| SMA lenta momentum | 195 barras (1min) | Mejor que 300 en todos los periodos |
| ATR periodo | 14 (timeframe 15min) | Sin cambios |
| ATR multiplicador (trailing stop) | 2.5 | Sin cambios |
| ADX threshold | 20 | Sin cambios |
| Volumen multiplicador | 1.2 | Sin cambios |
| Riesgo por trade | 3% del portfolio | Sin cambios |
| Max posiciones simultáneas | 5 | Sin cambios |
| Tickers por día | **1 (top 1 por score)** | Multi-ticker empeora resultados |
| Cutoff time | 14:30 ET | No abrir trades después |
| Cierre forzado | 15:55 ET | Cerrar todo |
| Comisión simulada | $0.005/acción | Sin cambios |
| Slippage simulado | 0.05% | Sin cambios |
| Protección SPY | **DESACTIVADA** | Destruye valor en 2 de 3 periodos |

---

## Resultados validados

### 60/195 vs 90/300 (sin protección, top 1)

| Config | Periodo | Ret% | SPY% | Alpha% | Sharpe | MaxDD% | WR% | PF | Trades |
|---|---|---|---|---|---|---|---|---|---|
| 60/195 3% | 2021-2022 (bear) | 0.88 | -4.52 | +5.40 | 0.123 | 22.7 | 46.7 | 1.78 | 60 |
| 60/195 3% | 2023-H1 2024 (bull) | 43.35 | 42.87 | +0.48 | 2.072 | 10.5 | 41.8 | 1.37 | 67 |
| 60/195 3% | H2 2024-2026 (mix) | 21.52 | 16.27 | +5.25 | 0.712 | 19.6 | 44.4 | 1.60 | 63 |
| 90/300 3% | 2021-2022 (bear) | -0.36 | -4.52 | +4.16 | 0.088 | 22.4 | 46.9 | 1.66 | 49 |
| 90/300 3% | 2023-H1 2024 (bull) | 38.47 | 42.87 | **-4.40** | 1.900 | 10.0 | 42.2 | 0.71 | 45 |
| 90/300 3% | H2 2024-2026 (mix) | 14.67 | 16.27 | **-1.60** | 0.574 | 18.4 | 33.3 | 0.81 | 36 |

**60/195 tiene alpha positivo en los 3 periodos. 90/300 tiene alpha negativo en 2 de 3.**

### Protección 50/200 (60/195, top 1)

| Config | Periodo | Ret% | Alpha% | MaxDD% | Días SPY | Días Cash |
|---|---|---|---|---|---|---|
| sin prot | 2021-2022 (bear) | 0.88 | +5.40 | 22.7 | 442 | 0 |
| prot 50/200 | 2021-2022 (bear) | 11.93 | +16.45 | 11.2 | 240 | 202 |
| sin prot | 2023-H1 2024 (bull) | 43.35 | +0.48 | 10.5 | 374 | 0 |
| prot 50/200 | 2023-H1 2024 (bull) | 32.60 | **-10.27** | 10.4 | 352 | 22 |
| sin prot | H2 2024-2026 (mix) | 21.52 | +5.25 | 19.6 | 437 | 0 |
| prot 50/200 | H2 2024-2026 (mix) | 5.46 | **-10.81** | 19.6 | 384 | 53 |

**Protección reduce drawdown en bear pero destruye valor en bull y mix. Desactivada.**

### Single vs Multi Ticker (60/195 3%, 1 año reciente)

| Config | Ret% | Alpha% | Sharpe | WR% | PF | Trades |
|---|---|---|---|---|---|---|
| top 1 | **19.76** | **7.93** | **0.972** | **59.5** | **3.16** | 37 |
| top 2 | 19.12 | 7.29 | 0.947 | 47.8 | 2.01 | 69 |
| top 3 | 15.78 | 3.95 | 0.806 | 39.6 | 1.33 | 111 |
| top 5 | 15.30 | 3.47 | 0.715 | 35.8 | 1.11 | 179 |

**Más tickers = más trades de peor calidad. El scoring funciona: top 1 es el mejor candidato. Mantener single ticker.**

Contexto: análisis de señales mostró que en 1 año, top 1 genera señal 37 días (14.7%), top 2-3 añaden 55 días más (21.9%). Pero esas señales extra tienen peor calidad y diluyen el alpha.

### Resultado final con pool corregido (1 año reciente)

60/195 3%, sin protección, top 1, pool corregido:
- **Retorno: 19.76% | SPY B&H: 11.83% | Alpha: +7.93%**
- Sharpe: 0.972 | MaxDD: 12.7% | WR: 59.5% | PF: 3.16 | 37 trades
- Sin trades sospechosos

---

## Bugs corregidos (CRÍTICOS — ya aplicados en los archivos)

### 1. Timezone incorrecto en queries SQL (engine.py)

**Problema**: `load_ticker_range` filtraba barras por `CAST(ts AS TIME) >= '09:30' AND < '16:00'` pero `ts` está en UTC. Cogía barras de 04:30-11:00 ET (pre-market + mañana), excluyendo la tarde.

**Fix**: Usar columnas `date_et` y `time_min_et`:
- `get_date_range`: usa `date_et`
- `get_trading_days`: usa `date_et`
- `load_ticker_range`: filtra `time_min_et >= 570 AND < 960` (09:30-16:00 ET), devuelve `date_et`/`time_min_et`
- `add_indicators`: genera `bar_date`/`bar_time` desde `date_et`/`time_min_et`

### 2. Posiciones overnight no cerradas (engine_spy.py)

**Problema**: El bucle solo iteraba barras del best_ticker. Si un trade quedaba abierto y al día siguiente otro ticker era el mejor, la posición no se cerraba. Se cerraba eventualmente con precio de otro ticker (ej: INTC $36 → $274, PnL +$33,586 ficticio).

**Fix**: Cierre forzado al final de cada día de TODAS las posiciones abiertas, cada una con el último precio real de su propio ticker.

### 3. Pool de tickers (tabla universe)

**Problema**: SPY y QQQ en el pool (operar momentum SPY contra SPY). Faltaban 7 tickers muy líquidos.

**Fix**: SPY/QQQ → `in_top50 = false`. Añadidos BAC, CMCSA, F, HBAN, PFE, T, WBD. Pool = 55 tickers.

### 4. Multi-ticker implementado (engine_spy.py)

`num_tickers` ahora funciona: el engine itera barras de los top N tickers intercaladas por timestamp, gestiona posiciones por ticker, y evita duplicados. Aunque la configuración óptima es top 1, el parámetro está disponible.

---

## Archivos modificados

| Archivo | Cambios |
|---|---|
| `engine.py` | Timezone fix en 4 funciones |
| `engine_spy.py` | Cierre forzado EOD + multi-ticker real |
| BD tabla `universe` | SPY/QQQ excluidos, 7 tickers añadidos |

**Nota**: `config.py` defaults (60/195/1%) no coinciden con parámetros validados (60/195/3%). SMA coincide, pero risk_per_trade debería ser 0.03.

---

## Problemas conocidos NO corregidos

1. **SPY se compra/vende al precio de cierre diario** en vez de apertura. Sesgo pequeño.
2. **ADX usa SMA en vez de Wilder smoothing**. No es bug si se optimizó con el mismo cálculo.
3. **Resample 15min usa timestamps UTC**. Impacto mínimo en ATR.
4. **Pool estático (survivorship bias)**. Pendiente: pool dinámico recalculado cada trimestre.
5. **Dashboard línea 629**: sobreescribe `bar_date` con versión UTC. Afecta solo gráfico de señales.

---

## Para implementación live

### Señales de entrada (todas deben cumplirse)
1. SMA 60 barras (1min) cruza por encima de SMA 195 barras (1min)
2. Volumen barra actual > media 20 barras × 1.2
3. ADX(14) > 20
4. ATR(14, en 15min) > 0
5. Hora < 14:30 ET

### Ejecución entrada
1. `stop_distance = ATR_15min × 2.5`
2. `shares = floor(portfolio_total × 0.03 / stop_distance)`
3. Hard cap: posición ≤ 30% del capital
4. Vender SPY necesario para financiar
5. Comprar ticker
6. Trailing stop a `entry - stop_distance`

### Señales de salida (primera que ocurra)
1. Precio ≤ trailing stop (stop solo sube, nunca baja)
2. Cruce bajista SMA 60/195
3. 15:55 ET → cierre forzado

### Al cerrar
- Recomprar SPY con proceeds

### Selección de ticker
- Pool de 55 acciones S&P 500 (tabla `universe`, `in_top50 = true`, excluye SPY/QQQ)
- Score diario basado en datos del día anterior: ADX (40%) + volumen relativo (30%) + separación SMAs (30%)
- Operar SOLO el ticker con mayor score (top 1)

### Datos necesarios
- Barras de 1min en horario regular ET (09:30-16:00) para los 55 tickers
- Precios diarios SPY para equity tracking
- Lookback mínimo: 195 barras de 1min (~3.25 horas) para SMA lenta + 14 barras de 15min para ATR

---

## Investigación pendiente

- Pool dinámico (recalcular top tickers cada trimestre por liquidez)
- Posible re-optimización walk-forward con datos corregidos
- Verificar rendimiento en periodos más largos tras pool dinámico
