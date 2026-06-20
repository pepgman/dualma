import duckdb

con = duckdb.connect(r"C:\OBR\data\market_data.duckdb", read_only=True)

missing = ['BAC', 'CMCSA', 'F', 'HBAN', 'PFE', 'T', 'WBD']

print("=== Datos 1min de tickers faltantes ===")
for t in missing:
    r = con.execute(f"""
        SELECT COUNT(*) as bars, MIN(date_et) as desde, MAX(date_et) as hasta
        FROM prices_1min
        WHERE ticker = '{t}' AND date_et IS NOT NULL
    """).fetchone()
    print(f"  {t}: {r[0]:>10,} barras  {r[1]} -> {r[2]}")

print()
print("=== SPY y QQQ como candidatos momentum (cuantas veces fueron best_ticker?) ===")
print("  (Esto requiere correr el backtest, pero al menos verificamos que estan en el pool)")
r = con.execute("""
    SELECT ticker FROM universe WHERE in_top50 = true AND ticker IN ('SPY', 'QQQ')
""").fetchdf()
print(f"  ETFs en pool: {r['ticker'].tolist()}")

con.close()
