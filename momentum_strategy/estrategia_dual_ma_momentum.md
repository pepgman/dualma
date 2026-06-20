# Estrategia: Dual Moving Average Momentum
## Con filtros de Volumen, ADX y Trailing Stop ATR

---

## 1. Fundamento Teórico

### 1.1 ¿Qué es el Momentum?

El momentum es uno de los fenómenos más estudiados y robustos en finanzas. La idea central es simple: **los activos que han subido tienden a seguir subiendo, y los que han bajado tienden a seguir bajando** — al menos durante un periodo de tiempo.

Este efecto se ha documentado en mercados de todo el mundo desde los años 90 (Jegadeesh & Titman, 1993). Existen varias explicaciones:

- **Behavioral**: Los inversores reaccionan lentamente a nueva información (underreaction), lo que provoca que las tendencias se prolonguen.
- **Herding**: Cuando un activo sube, atrae más compradores, creando un ciclo de retroalimentación positiva.
- **Flujos institucionales**: Los fondos grandes mueven posiciones gradualmente durante días/semanas, manteniendo la presión compradora o vendedora.

### 1.2 ¿Qué es la Reversión a la Media?

Es el concepto opuesto: los precios tienden a volver a un promedio histórico después de desviarse. Tu algoritmo anterior (RSI) se basaba en esto.

**¿Por qué elegimos momentum en vez de reversión a la media?**

| Característica | Reversión a la media | Momentum |
|---|---|---|
| Funciona mejor en | Mercados laterales (ranging) | Mercados con tendencia |
| Riesgo principal | Atrapado en tendencia fuerte contra ti | Whipsaws en mercados laterales |
| Win rate típico | Alto (60-70%) pero ganancias pequeñas | Moderado (40-55%) pero ganancias grandes |
| Ratio dificultad/rendimiento | Medio | **Alto** (más simple, más robusto) |
| Adaptabilidad a ETFs | Moderada | **Excelente** (ETFs capturan tendencias sectoriales) |

### 1.3 ¿Por qué Medias Móviles?

Las medias móviles (Moving Averages) son el indicador más básico para detectar tendencia. Usamos dos:

- **SMA rápida (corto plazo)**: Reacciona rápido a cambios de precio. Refleja el "sentimiento reciente".
- **SMA lenta (largo plazo)**: Se mueve despacio. Refleja la "tendencia de fondo".

Cuando la SMA rápida cruza por encima de la lenta, indica que el precio reciente está subiendo más rápido que la tendencia de fondo → **señal alcista**.

Cuando cruza por debajo → **señal bajista**.

```
Precio
  │
  │         ╱ SMA rápida (20)
  │    ╱╲  ╱
  │   ╱  ╲╱  ← CRUCE ALCISTA (señal de compra)
  │  ╱   ╱╲
  │ ╱   ╱  ╲  SMA lenta (50)
  │╱   ╱
  └────────────────── Tiempo
```

---

## 2. El Problema de las Señales Falsas

El cruce de medias por sí solo genera muchas señales falsas, especialmente en mercados laterales. Por ejemplo:

```
Precio
  │
  │    ╱╲    ╱╲    ╱╲
  │   ╱  ╲  ╱  ╲  ╱  ╲     ← Mercado lateral: múltiples
  │  ╱    ╲╱    ╲╱    ╲       cruces falsos (whipsaws)
  │ ╱                   ╲
  │╱                     ╲
  └──────────────────────── Tiempo
       ↑  ↑  ↑  ↑  ↑  ↑
       Compra/Venta/Compra/Venta... → PÉRDIDAS
```

Para solucionar esto, añadimos **dos filtros de confirmación**:

### 2.1 Filtro de Volumen

El volumen es la cantidad de acciones negociadas. Un cruce de medias acompañado de alto volumen tiene mayor probabilidad de ser una señal real, porque indica que hay participación fuerte del mercado detrás del movimiento.

**Regla**: El volumen en el momento del cruce debe ser mayor que la media de volumen de los últimos N periodos, multiplicada por un factor.

```
Volumen debe ser > Media_Volumen(20 periodos) × 1.2
```

Si el volumen es bajo en el cruce, lo ignoramos — probablemente es ruido.

### 2.2 Filtro ADX (Average Directional Index)

El ADX mide la **fuerza de la tendencia**, sin importar la dirección. Su rango va de 0 a 100:

| ADX | Interpretación |
|---|---|
| 0 – 20 | No hay tendencia (mercado lateral) |
| 20 – 40 | Tendencia moderada |
| 40 – 60 | Tendencia fuerte |
| 60+ | Tendencia muy fuerte |

**Regla**: Solo entramos si ADX > 20 (confirma que hay tendencia real).

```
                     ADX
  60 ┤                          ╱╲
     │                         ╱  ╲
  40 ┤                   ╱╲   ╱    ╲
     │                  ╱  ╲ ╱      ╲
  20 ┤─ ─ ─ ─ ─ ─ ─ ─╱─ ─ ╳ ─ ─ ─ ─╲─ ─ ─  ← UMBRAL
     │    ╱╲     ╱╲  ╱              ╲
   0 ┤───╱──╲───╱──╲╱                ╲───
     └────────────────────────────────────
          ↑         ↑                  ↑
       Lateral   Empieza           Tendencia
       (NO operar) tendencia       se agota
                 (SÍ operar)
```

---

## 3. Lógica Completa de la Estrategia

### 3.1 Condiciones de Entrada LONG (compra)

Se deben cumplir **TODAS** simultáneamente:

```
┌─────────────────────────────────────────────────┐
│              ENTRADA LONG                        │
│                                                  │
│  1. SMA_rápida CRUZA POR ENCIMA de SMA_lenta    │
│     (cruce alcista en esta barra)                │
│                                                  │
│  AND                                             │
│                                                  │
│  2. Volumen_actual > Media_Volumen × 1.2         │
│     (participación del mercado confirma)          │
│                                                  │
│  AND                                             │
│                                                  │
│  3. ADX > 20                                     │
│     (hay tendencia, no es mercado lateral)        │
│                                                  │
│  → COMPRAR                                       │
└─────────────────────────────────────────────────┘
```

### 3.2 Condiciones de Entrada SHORT (venta en corto)

Se deben cumplir **TODAS** simultáneamente:

```
┌─────────────────────────────────────────────────┐
│              ENTRADA SHORT                       │
│                                                  │
│  1. SMA_rápida CRUZA POR DEBAJO de SMA_lenta    │
│     (cruce bajista en esta barra)                │
│                                                  │
│  AND                                             │
│                                                  │
│  2. Volumen_actual > Media_Volumen × 1.2         │
│     (participación del mercado confirma)          │
│                                                  │
│  AND                                             │
│                                                  │
│  3. ADX > 20                                     │
│     (hay tendencia, no es mercado lateral)        │
│                                                  │
│  → VENDER EN CORTO                               │
└─────────────────────────────────────────────────┘
```

### 3.3 Condiciones de Salida

Hay **dos motivos** de salida para cada dirección. Se ejecuta el que ocurra primero:

**Para posiciones LONG:**

```
SALIDA 1: Cruce bajista
  → SMA_rápida cruza por debajo de SMA_lenta

SALIDA 2: Trailing Stop (ATR)
  → El precio cae por debajo del trailing stop

  Lo que ocurra PRIMERO → CERRAR POSICIÓN
```

**Para posiciones SHORT:**

```
SALIDA 1: Cruce alcista
  → SMA_rápida cruza por encima de SMA_lenta

SALIDA 2: Trailing Stop (ATR)
  → El precio sube por encima del trailing stop

  Lo que ocurra PRIMERO → CERRAR POSICIÓN
```

---

## 4. Trailing Stop con ATR

### 4.1 ¿Qué es el ATR?

El ATR (Average True Range) mide la **volatilidad** del activo. Es el promedio del "rango verdadero" de las últimas N barras. El rango verdadero de una barra es el mayor de:

```
True Range = MAX(
    High - Low,                    ← Rango de la barra actual
    |High - Close_anterior|,       ← Gap alcista
    |Low - Close_anterior|         ← Gap bajista
)

ATR(14) = Media móvil del True Range de las últimas 14 barras
```

### 4.2 ¿Cómo funciona el Trailing Stop?

El trailing stop es un stop-loss que **se mueve a favor** de la operación pero **nunca retrocede**. Usamos el ATR para calcular la distancia:

```
Stop_distance = ATR × multiplicador (2.5)
```

**Ejemplo para LONG** (entrada a $100, ATR = $2):

```
Precio
  │
  │                    ●  $108
  │                   ╱
  │               ●  ╱    $106       Stop sube a: 108 - 5 = $103
  │              ╱  ╱
  │          ●  ╱  ╱       $104      Stop sube a: 106 - 5 = $101
  │         ╱  ╱
  │     ●  ╱               $102      Stop sube a: 104 - 5 = $99
  │    ╱  ╱
  │ ● ╱                    $100      Stop inicial: 100 - 5 = $95
  │  ╱
  │ ╱  Precio
  │╱
  │─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─
  │         ╱              $99  ←── Stop (solo sube, nunca baja)
  │    ╱───╱               $95  ←── Stop inicial
  │───╱
  └────────────────────────────── Tiempo
       Trailing Stop
```

**El stop solo sube (en LONG) o solo baja (en SHORT). Nunca retrocede.** Esto protege las ganancias acumuladas mientras deja correr la tendencia.

**Ejemplo para SHORT** (entrada a $100, ATR = $2):

```
  │───╲
  │    ╲───╲               $105 ←── Stop inicial
  │         ╲              $101 ←── Stop (solo baja, nunca sube)
  │─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─
  │╲
  │ ╲  Precio
  │  ╲
  │ ● ╲                    $100      Stop inicial: 100 + 5 = $105
  │    ╲  ╲
  │     ●  ╲               $98       Stop baja a: 100 + 5 = $105 (no cambia)
  │         ╲  ╲
  │          ●  ╲          $96       Stop baja a: 98 + 5 = $103
  │              ╲  ╲
  │               ●  ╲    $94       Stop baja a: 96 + 5 = $101
  └────────────────────────────── Tiempo
```

---

## 5. Gestión de Riesgo

### 5.1 Position Sizing (Tamaño de Posición)

No arriesgamos una cantidad fija de dinero. Calculamos el tamaño de cada posición en función del riesgo:

```
Riesgo por operación = 1% del capital

Capital = $10,000
Riesgo = $10,000 × 0.01 = $100

Si el stop está a $2.50 del precio de entrada:
  Número de acciones = $100 / $2.50 = 40 acciones

Si el stop está a $0.50 del precio de entrada:
  Número de acciones = $100 / $0.50 = 200 acciones
```

Esto significa que **siempre arriesgamos lo mismo ($100) independientemente de la volatilidad del activo**. En activos volátiles compramos menos acciones; en activos estables, más.

### 5.2 Gestión de Cartera

| Parámetro | Valor |
|---|---|
| Capital inicial | $10,000 |
| Riesgo por operación | 1% ($100) |
| Posiciones simultáneas máximas | 5 |
| Direcciones | LONG y SHORT |
| Comisión estimada | $0.005 por acción |
| Slippage estimado | 0.05% del precio |

**Regla de priorización**: Cuando hay más señales que posiciones disponibles, priorizamos por **fuerza del ADX** (mayor ADX = tendencia más fuerte = mayor prioridad).

### 5.3 Diagrama de Flujo del Riesgo

```
                    NUEVA SEÑAL
                        │
                        ▼
              ┌─────────────────┐
              │ ¿Hay posiciones │
              │  disponibles?   │
              │  (< 5 abiertas) │
              └────────┬────────┘
                  │         │
                 SÍ         NO
                  │         │
                  ▼         ▼
          Calcular size   IGNORAR
                  │       señal
                  ▼
         ┌────────────────┐
         │ stop_distance  │
         │ = ATR × 2.5    │
         └───────┬────────┘
                 │
                 ▼
         ┌────────────────┐
         │    shares =    │
         │  $100 / stop   │
         │   distance     │
         └───────┬────────┘
                 │
                 ▼
         ┌────────────────┐
         │ ¿shares × price│    NO
         │ > capital      │───────→ IGNORAR
         │ disponible?    │
         └───────┬────────┘
                 │
                SÍ (cabe)
                 │
                 ▼
            ABRIR POSICIÓN
```

---

## 6. Parámetros del Algoritmo

### 6.1 Valores por defecto

| Parámetro | Valor | Justificación |
|---|---|---|
| `fast_period` | 20 barras | ~20 minutos de mercado. Captura momentum de corto plazo |
| `slow_period` | 50 barras | ~50 minutos. Filtra ruido, define tendencia intermedia |
| `vol_period` | 20 barras | Ventana para media de volumen |
| `vol_multiplier` | 1.2 | Volumen debe ser 20% superior a la media |
| `adx_period` | 14 barras | Estándar de Wilder para ADX |
| `adx_threshold` | 20 | Por debajo no hay tendencia significativa |
| `atr_period` | 14 barras | Estándar de Wilder para ATR |
| `atr_multiplier` | 2.5 | Distancia del stop = 2.5× la volatilidad |
| `risk_per_trade` | 0.01 | 1% del capital por operación |
| `max_positions` | 5 | Máximo de posiciones simultáneas |
| `commission` | 0.005 | $0.005 por acción |
| `slippage_pct` | 0.0005 | 0.05% de slippage |

### 6.2 Nota sobre el timeframe

Con datos de 1 minuto, estas ventanas (20 y 50 barras) representan periodos intradía muy cortos. Esto es intencional: buscamos capturar momentum intradía, no swing trading de días/semanas. Las operaciones típicas durarán entre minutos y pocas horas.

**Importante**: Estos son valores iniciales. Después del primer backtest, optimizaremos estos parámetros con los datos reales.

---

## 7. Pseudocódigo

```
════════════════════════════════════════════════════════════
 INICIALIZACIÓN
════════════════════════════════════════════════════════════

capital = 10000
max_positions = 5
risk_per_trade = 0.01
posiciones_abiertas = {}

PARA CADA ticker EN los 500 tickers del S&P 500:
    cargar datos 1min de DuckDB (solo 09:30 - 16:00)
    calcular indicadores:
        sma_fast  = SMA(close, 20)
        sma_slow  = SMA(close, 50)
        vol_sma   = SMA(volume, 20)
        adx       = ADX(high, low, close, 14)
        atr       = ATR(high, low, close, 14)

════════════════════════════════════════════════════════════
 BUCLE PRINCIPAL (barra por barra, ordenado por timestamp)
════════════════════════════════════════════════════════════

PARA CADA barra (ts, open, high, low, close, volume):

    ── PASO 1: GESTIONAR POSICIONES ABIERTAS ──

    PARA CADA posición EN posiciones_abiertas[ticker]:

        SI posición es LONG:
            nuevo_stop = close - (atr × 2.5)
            SI nuevo_stop > posición.trailing_stop:
                posición.trailing_stop = nuevo_stop    # Solo sube

            SI close <= posición.trailing_stop:
                CERRAR posición (motivo: "trailing_stop")

            SI sma_fast CRUZA POR DEBAJO de sma_slow:
                CERRAR posición (motivo: "cruce_bajista")

        SI posición es SHORT:
            nuevo_stop = close + (atr × 2.5)
            SI nuevo_stop < posición.trailing_stop:
                posición.trailing_stop = nuevo_stop    # Solo baja

            SI close >= posición.trailing_stop:
                CERRAR posición (motivo: "trailing_stop")

            SI sma_fast CRUZA POR ENCIMA de sma_slow:
                CERRAR posición (motivo: "cruce_alcista")

    ── PASO 2: BUSCAR NUEVAS ENTRADAS ──

    SI número_posiciones_abiertas >= max_positions:
        CONTINUAR (no buscar más entradas)

    # SEÑAL LONG
    SI sma_fast CRUZA POR ENCIMA de sma_slow
       AND volume > vol_sma × 1.2
       AND adx > 20:

        stop_distance = atr × 2.5
        riesgo = capital × risk_per_trade
        shares = FLOOR(riesgo / stop_distance)
        coste = shares × close

        SI coste <= capital_disponible AND shares > 0:
            ABRIR LONG(ticker, shares, stop = close - stop_distance)

    # SEÑAL SHORT
    SI sma_fast CRUZA POR DEBAJO de sma_slow
       AND volume > vol_sma × 1.2
       AND adx > 20:

        stop_distance = atr × 2.5
        riesgo = capital × risk_per_trade
        shares = FLOOR(riesgo / stop_distance)
        coste = shares × close

        SI coste <= capital_disponible AND shares > 0:
            ABRIR SHORT(ticker, shares, stop = close + stop_distance)

════════════════════════════════════════════════════════════
 FIN DEL DÍA
════════════════════════════════════════════════════════════

    # Opción: cerrar todas las posiciones al final del día
    # o mantenerlas overnight (configurable)

════════════════════════════════════════════════════════════
 CÁLCULO DE MÉTRICAS
════════════════════════════════════════════════════════════

DESPUÉS de procesar todos los datos:
    calcular:
        - Retorno total y CAGR
        - Sharpe Ratio (retorno ajustado por riesgo)
        - Sortino Ratio (penaliza solo volatilidad negativa)
        - Max Drawdown (máxima caída desde un pico)
        - Win Rate (% de operaciones ganadoras)
        - Profit Factor (ganancias brutas / pérdidas brutas)
        - SQN (System Quality Number)
```

---

## 8. Ejemplo Paso a Paso

Supongamos que estamos analizando **AAPL** a las 10:45:

```
Estado actual:
  Capital:           $10,000
  Posiciones:        2 abiertas (MSFT long, GOOGL short)
  Capital en uso:    $4,200

Barra actual (10:45):
  AAPL Close:        $189.50
  SMA_fast(20):      $188.80  (era $189.60 en barra anterior)
  SMA_slow(50):      $189.00  (era $189.10 en barra anterior)
  Volume:            3,500
  Vol_SMA(20):       2,100    → 2,100 × 1.2 = 2,520
  ADX(14):           28.5
  ATR(14):           $1.80
```

**Evaluación:**

```
1. ¿Cruce? SMA_fast pasó de 189.60 (encima de 189.10) a
   188.80 (debajo de 189.00)
   → SÍ, cruce BAJISTA ✓

2. ¿Volumen? 3,500 > 2,520
   → SÍ ✓

3. ¿ADX? 28.5 > 20
   → SÍ ✓

4. ¿Posiciones disponibles? 2 < 5
   → SÍ ✓

→ SEÑAL SHORT CONFIRMADA
```

**Cálculo de position sizing:**

```
stop_distance  = ATR × 2.5 = $1.80 × 2.5 = $4.50
riesgo         = $10,000 × 0.01 = $100
shares         = FLOOR($100 / $4.50) = 22 acciones
coste          = 22 × $189.50 = $4,169
capital_disponible = $10,000 - $4,200 = $5,800

$4,169 <= $5,800 → ABRIR SHORT

  Entrada:       $189.50
  Stop inicial:  $189.50 + $4.50 = $194.00
  Riesgo real:   22 × $4.50 = $99.00 (~1% del capital)
```

---

## 9. Métricas de Evaluación

Después del backtest, evaluaremos la estrategia con estas métricas:

| Métrica | Qué mide | Objetivo mínimo |
|---|---|---|
| **CAGR** | Retorno anualizado compuesto | > 10% |
| **Sharpe Ratio** | Retorno por unidad de riesgo | > 1.0 |
| **Sortino Ratio** | Como Sharpe pero solo penaliza caídas | > 1.5 |
| **Max Drawdown** | Mayor caída pico-a-valle | < 20% |
| **Win Rate** | % de operaciones ganadoras | > 40% |
| **Profit Factor** | Ganancias brutas / Pérdidas brutas | > 1.3 |
| **SQN** | Calidad del sistema (Van Tharp) | > 2.0 |

### Interpretación del SQN:

| SQN | Calificación |
|---|---|
| < 1.5 | Pobre — no operar |
| 1.5 – 2.0 | Por debajo del promedio |
| 2.0 – 3.0 | Promedio |
| 3.0 – 5.0 | Bueno |
| 5.0 – 7.0 | Excelente |
| > 7.0 | Santo Grial |

---

## 10. Adaptación a tus Datos

### 10.1 Estructura de la BD

La estrategia consultará directamente tu DuckDB:

| Tabla | Uso |
|---|---|
| `prices_1min` | Datos OHLCV de 1 minuto (fuente principal) |
| `universe` | Lista de tickers top 50 (para filtrado opcional) |
| `prices_daily` | Contexto de tendencia de mayor timeframe (opcional) |

### 10.2 Query principal de datos

```sql
SELECT ts, open, high, low, close, volume, vwap
FROM prices_1min
WHERE ticker = ?
  AND ts::time >= '09:30:00'
  AND ts::time < '16:00:00'
ORDER BY ts
```

### 10.3 Particularidades de los datos

- **Barras faltantes**: Los datos solo incluyen barras con actividad. No se rellenan huecos — los indicadores se calculan sobre barras reales existentes.
- **Horario**: Solo 09:30 – 16:00 (horario regular NYSE).
- **500 tickers**: Se testean todos y se rankean por rendimiento.

---

## 11. Limitaciones y Riesgos

Es importante ser honesto sobre lo que esta estrategia **NO** puede hacer:

1. **Overfitting**: Si optimizamos demasiado los parámetros con datos históricos, la estrategia puede funcionar perfectamente en el backtest pero fallar en mercado real. Mitigaremos esto con walk-forward testing.

2. **Slippage real**: En datos de 1 minuto, el precio al que simulamos la ejecución puede diferir del precio real, especialmente en acciones de baja liquidez.

3. **Costes de shorting**: Vender en corto tiene costes adicionales (borrow fees) que varían por acción y por día. El backtest estimará un coste fijo, pero el real puede ser mayor.

4. **Cambios de régimen**: Un mercado que fue tendencial puede volverse lateral (y viceversa). La estrategia sufrirá en periodos laterales prolongados.

5. **Datos de 1 minuto con huecos**: Al no rellenar barras vacías, los indicadores pueden comportarse de forma diferente a lo esperado en periodos de baja liquidez.

---

## 12. Próximos Pasos

1. **Validar este documento contigo** — asegurarnos de que la lógica tiene sentido y estás de acuerdo con todas las reglas.
2. **Construir el engine de backtest** — módulo a módulo, validando cada parte.
3. **Ejecutar primer backtest** — con parámetros por defecto sobre los 500 tickers.
4. **Analizar resultados** — identificar qué tickers y condiciones funcionan mejor.
5. **Optimizar parámetros** — walk-forward para evitar overfitting.
6. **Comparar con benchmark** — ¿supera a buy-and-hold del SPY?

---

*Documento generado para revisión. No constituye asesoramiento financiero. Operar con dinero real conlleva riesgo de pérdida.*
