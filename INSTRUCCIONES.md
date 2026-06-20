# Dual MA Momentum — Guía de instalación y configuración

## 1. Instalación de dependencias

Ejecuta esto en tu terminal:

```bash
pip install streamlit duckdb pandas numpy plotly
```

Verifica que todo funciona:

```bash
streamlit --version
python -c "import duckdb; print(duckdb.__version__)"
```

## 2. Estructura del proyecto

Crea una carpeta para el proyecto y coloca los archivos dentro:

```bash
mkdir momentum_strategy
cd momentum_strategy
```

Los archivos que iremos creando:

```
momentum_strategy/
├── config.py           ← (este archivo)
├── engine.py           ← (siguiente paso)
├── optimizer.py        ← (paso 3)
└── dashboard.py        ← (paso 4)
```

## 3. Configuración

Abre `config.py` y cambia `DB_PATH` a la ruta de tu archivo .duckdb.

## 4. Ejecutar el dashboard (cuando esté listo)

```bash
cd momentum_strategy
streamlit run dashboard.py
```

Se abrirá automáticamente en tu navegador en http://localhost:8501
