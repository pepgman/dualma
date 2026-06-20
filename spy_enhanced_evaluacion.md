# SPY Enhanced + Protección 50/200 — Resumen para Evaluación

## Qué es

Estrategia de trading algorítmico intradía sobre acciones del S&P 500 con tres capas:

1. **Base SPY**: 100% del capital invertido en el ETF SPY (acciones reales)
2. **Momentum intradía**: Cuando hay señal, vende parte del SPY, opera un ticker del S&P 500, y al cerrar recompra SPY con los proceeds
3. **Protección 50/200**: Si la SMA 50 diaria del SPY cruza por debajo de la SMA 200 diaria, vende todo el SPY a cash. El momentum sigue operando siempre.

## Cómo funciona paso a paso

### Inicio de cada día:

1. Verificar protección: ¿SMA 50 > SMA 200 del SPY al cierre de ayer?
   - Sí → comprar SPY con todo el cash disponible (si no tenemos)
   - No → vender todo el SPY (si tenemos), mantener cash
2. Calcular score de 50 tickers del S&P 500 para elegir candidato de momentum
3. Monitorizar datos de 1 minuto del ticker candidato

### Señal de entrada momentum (todas deben cumplirse):

- SMA rápida (90 barras 1min) cruza por encima de SMA lenta (300 barras 1min)
- Volumen actual > media 20 barras × 1.2
- ADX (14) > 20
- ATR (14, en timeframe de 15 minutos) > 0

### Ejecución de entrada:

1. Calcular position sizing: `shares = floor(valor_total_portfolio × 0.03 / (ATR_15min × 2.5))`
2. Hard cap: posición no puede superar 30% del capital
3. Si no hay cash suficiente, vender shares de SPY necesarias
4. Comprar el ticker
5. Establecer trailing stop a `entry_price - ATR_15min × 2.5`

### Señales de salida (la primera que ocurra):

- Trailing stop tocado (el stop solo sube, nunca baja)
- Cruce bajista de SMA 90/300
- Cierre forzado a las 15:55 ET (intradía puro, no overnight)

### Al cerrar un trade de momentum:

- Si estamos en modo SPY (protección OK): recomprar SPY con los proceeds
- Si estamos en modo cash (protección activa): mantener proceeds en cash

## Parámetros

| Parámetro | Valor | Origen |
|---|---|---|
| SMA rápida momentum | 90 barras (1min) | Walk-forward optimizado |
| SMA lenta momentum | 300 barras (1min) | Walk-forward optimizado |
| ATR periodo | 14 (timeframe 15min) | Walk-forward optimizado |
| ATR multiplicador (trailing stop) | 2.5 | Walk-forward optimizado |
| ADX threshold | 20 | Walk-forward optimizado |
| Volumen multiplicador | 1.2 | Walk-forward optimizado |
| Riesgo por trade | 3% del portfolio | Walk-forward optimizado |
| Max posiciones simultáneas | 5 | Configuración |
| SMA rápida protección SPY | 50 días | Seleccionado manualmente |
| SMA lenta protección SPY | 200 días | Seleccionado manualmente |
| Cierre forzado | 15:55 ET | Fijo |
| Comisión simulada | $0.005/acción | Estimación IBKR |
| Slippage simulado | 0.05% | Estimación conservadora |

## Walk-Forward Validation de los parámetros momentum

- **Optimización** en 2024-04-01 → 2025-03-31 (1 año): Sharpe 2.15, Win Rate 70%
- **Validación** en 2021-04-01 → 2024-03-31 (3 años no vistos): Retorno 41.03%, Sharpe 1.82, Win Rate 60.7%, Profit Factor 3.81, Max DD 2.0%
- Los parámetros de protección SPY (50/200) NO fueron optimizados. Son la combinación estándar conocida como "golden cross / death cross".

## Resultados del backtest

### SPY Enhanced CON protección 50/200 (Single Ticker, 3% riesgo):

| Periodo | Retorno | SPY B&H | Alpha | Max DD | Sharpe | PF | Win Rate | Trades | Días SPY | Días Cash |
|---|---|---|---|---|---|---|---|---|---|---|
| 2022 | -0.79% | -19.77% | +18.98% | 12.9% | -0.02 | 7.68 | 85.7% | 14 | 61 (23%) | 209 (77%) |
| 2023 | +21.07% | +23.34% | -2.27% | 9.0% | 1.67 | 2.55 | 55.6% | 27 | 241 (90%) | 27 (10%) |
| 5 años (2021-2026) | +112.68% | +64.63% | +48.05% | 19.5% | 1.16 | 3.72 | 60.2% | 103 | 1054 (78.5%) | 289 (21.5%) |

### Para referencia — otras configuraciones testadas:

| Configuración | Periodo | Retorno | Max DD | Sharpe | Trades |
|---|---|---|---|---|---|
| SPY Enhanced SIN protección | 2022 | -11.85% | 20.9% | -0.42 | 14 |
| SPY Enhanced SIN protección | 2023 | +29.23% | 8.9% | 2.06 | 27 |
| SPY Enhanced SIN protección | 1 año reciente | +22.55% | 4.6% | 1.90 | 20 |
| SPY Enhanced SIN protección | 5 años | **No medido** | — | — | — |
| Momentum solo Multi Top 3 | 5 años | 90.55% | 2.4% | 2.52 | 266 |
| Momentum solo Single 3% | 5 años | 195.53% | 5.8% | 1.77 | 103 |

## Datos utilizados

- **Base de datos**: DuckDB en `C:\OBR\data\market_data.duckdb`
- **Datos 1 minuto**: ~236M filas, ~500 tickers S&P 500, desde abril 2021
- **Datos diarios**: ~134K filas, mismo periodo
- **Pool de selección**: Top 50 tickers por liquidez/volumen (tabla `universe`)
- **Timestamps**: Almacenados en UTC, convertidos a ET para la lógica

## Cómo se calcula la equity diaria

```
equity = cash + (spy_shares × precio_SPY_del_día) + (momentum_shares × entry_price)
```

El precio del SPY se toma de `prices_daily`. Si no hay precio para un día, se usa el último precio conocido.

## Cómo funciona la protección

Evaluada una vez al día, basada en el cierre del día anterior:

- SMA 50 diaria SPY > SMA 200 diaria SPY → estar en SPY
- SMA 50 diaria SPY < SMA 200 diaria SPY → salir a cash

La SMA 200 necesita 400 días de lookback para estar calculada desde el primer día del backtest. Sin suficiente lookback, la señal de protección no existe y el sistema no entra en SPY.

## Bug encontrado y corregido

Al cerrar trades de momentum, los proceeds se reinvertían automáticamente en SPY **aunque la protección dijera "cash"**. Esto creaba un ciclo destructivo: comprar SPY → protección vende a pérdida → momentum cierra → recompra SPY → protección vende otra vez. Capital de $10,000 → $380 antes del fix.

Corrección: verificar `in_spy` antes de recomprar SPY con los proceeds del momentum.

```python
# CORRECTO
if in_spy and spy_price > 0:
    new_spy = int(proceeds / spy_price)
    spy_shares += new_spy
    cash += proceeds - (new_spy * spy_price)
else:
    cash += proceeds  # No recomprar SPY si protección dice cash
```

## Coste de oportunidad conocido

Cuando vendemos 1 share de SPY para operar momentum, perdemos la subida (o evitamos la bajada) del SPY durante ese tiempo. En años alcistas, el alpha real del momentum es menor que el retorno del momentum aislado:

- Momentum solo 2023: +10.09%
- SPY Enhanced 2023: +29.23% (no +33.43% que sería 10.09% + 23.34%)
- Diferencia: ~4% de coste de oportunidad

Esto no es un bug, es el coste real de la mecánica de compra/venta de shares.

## Problemas potenciales para implementación live

1. Reconciliación al arranque si el sistema se reinicia con posiciones abiertas
2. Cash residual acumulado por redondeo de shares
3. Correlación entre trades de momentum en caídas del mercado
4. Protección SMA 50/200 no protege contra crashes rápidos (necesita semanas para reaccionar)
5. ATR de 15 minutos no disponible hasta ~12:45 ET del primer día sin historia precargada
6. SMAs de 300 barras necesitan ~5 horas de datos para calcularse
7. Datos del backtest tienen huecos (minutos sin actividad), datos live serán continuos

## Archivos del backtest

```
C:\dualma\
├── config.py          → Parámetros y constantes
├── engine.py          → Motor momentum (Single/Multi Ticker) con cutoff time
├── engine_spy.py      → Motor SPY Enhanced (SPY base + momentum + protección)
├── optimizer.py       → Grid search
├── dashboard.py       → Streamlit UI (3 modos: Single/Multi/SPY Enhanced)
```

## Preguntas abiertas

1. ¿Los parámetros de protección 50/200 deberían optimizarse o es mejor dejarlos estándar?
2. ¿Qué impacto tendría la protección con otros valores (ej: 30/150)?
3. ¿Deberíamos implementar un cutoff time (ej: 14:30 ET) para no abrir trades tarde? (Testado: no tuvo impacto con SMA 90/300 porque los cruces ocurren antes)
4. No tenemos backtest de SPY Enhanced SIN protección en 5 años completos
