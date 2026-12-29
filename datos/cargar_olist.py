import getpass
from pathlib import Path
import pandas as pd
from sqlalchemy import create_engine

clave = getpass.getpass("Contraseña de olist_admin: ")
motor = create_engine(f"postgresql+psycopg://olist_admin:{clave}@localhost/olist")

for csv in sorted(Path.home().joinpath("datos-olist").glob("*.csv")):
    tabla = csv.stem.replace("olist_", "").replace("_dataset", "")
    datos = pd.read_csv(csv)
    for columna in datos.columns:
        if "date" in columna or "timestamp" in columna or columna.endswith("_at"):
            datos[columna] = pd.to_datetime(datos[columna], errors="coerce")
    datos.to_sql(tabla, motor, if_exists="replace", index=False, chunksize=10000)
    print(f"{tabla}: {len(datos)} filas")
