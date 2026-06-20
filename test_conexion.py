from config import DB_PATH
import duckdb

con = duckdb.connect(DB_PATH, read_only=True)
count = con.execute("SELECT COUNT(*) FROM prices_1min").fetchone()[0]
print(f"Conexión OK: {count:,} filas en prices_1min")
con.close()