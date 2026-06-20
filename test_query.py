from engine import get_connection

con = get_connection()

# Test 1: ¿Hay datos el último día?
print("=== Últimos 3 días con datos ===")
print(con.execute("""
    SELECT CAST(ts AS DATE) as fecha, COUNT(*) as barras
    FROM prices_1min
    WHERE ticker = 'AAPL'
    GROUP BY fecha
    ORDER BY fecha DESC
    LIMIT 3
""").fetchdf().to_string())

# Test 2: ¿Funciona el filtro horario?
print("\n=== Filtro horario 09:30-16:00 (último día con datos) ===")
print(con.execute("""
    SELECT COUNT(*) as barras, MIN(ts) as desde, MAX(ts) as hasta
    FROM prices_1min
    WHERE ticker = 'AAPL'
      AND CAST(ts AS DATE) = '2026-03-20'
      AND CAST(ts AS TIME) >= TIME '09:30:00'
      AND CAST(ts AS TIME) < TIME '16:00:00'
""").fetchdf().to_string())

# Test 3: ¿Qué horas hay ese día?
print("\n=== Distribución horaria 2026-03-20 ===")
print(con.execute("""
    SELECT EXTRACT(HOUR FROM ts) as hora, COUNT(*) as barras
    FROM prices_1min
    WHERE ticker = 'AAPL'
      AND CAST(ts AS DATE) = '2026-03-20'
    GROUP BY hora
    ORDER BY hora
""").fetchdf().to_string())

con.close()