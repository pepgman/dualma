import duckdb

con = duckdb.connect(r"C:\OBR\data\market_data.duckdb", read_only=False)

# 1. Quitar SPY y QQQ del pool de momentum
print("=== Quitando SPY y QQQ del top50 ===")
con.execute("UPDATE universe SET in_top50 = false WHERE ticker IN ('SPY', 'QQQ')")
print("  SPY y QQQ: in_top50 = false")

# 2. Añadir tickers faltantes
missing = ['BAC', 'CMCSA', 'F', 'HBAN', 'PFE', 'T', 'WBD']
print(f"\n=== Añadiendo {len(missing)} tickers faltantes ===")
for t in missing:
    # Verificar si ya existe en universe
    exists = con.execute(f"SELECT COUNT(*) FROM universe WHERE ticker = '{t}'").fetchone()[0]
    if exists:
        con.execute(f"UPDATE universe SET in_top50 = true WHERE ticker = '{t}'")
        print(f"  {t}: actualizado in_top50 = true")
    else:
        con.execute(f"""
            INSERT INTO universe (ticker, in_top50)
            VALUES ('{t}', true)
        """)
        print(f"  {t}: insertado con in_top50 = true")

# 3. Verificar resultado
print(f"\n=== Pool final ===")
df = con.execute("""
    SELECT ticker FROM universe WHERE in_top50 = true ORDER BY ticker
""").fetchdf()
print(f"Total tickers: {len(df)}")
print(df['ticker'].tolist())

# Verificar que SPY y QQQ no estan
check = con.execute("""
    SELECT ticker, in_top50 FROM universe WHERE ticker IN ('SPY', 'QQQ')
""").fetchdf()
print(f"\nSPY/QQQ status:")
print(check.to_string())

con.close()
print("\nDone. BD actualizada.")
