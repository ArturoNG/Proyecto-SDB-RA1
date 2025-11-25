import csv
import json
from datetime import datetime

# -------------------------
# Leer CSV como lista de dicts
# -------------------------
def read_csv_as_dicts(csv_path):
    rows = []
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows

# -------------------------
# Normalizar columnas: minúsculas y sin espacios
# -------------------------
def normalize_columns(rows):
    normalized = []
    for row in rows:
        new_row = {k.lower().replace(" ", "_"): v for k, v in row.items()}
        normalized.append(new_row)
    return normalized

# -------------------------
# Deduplicar usando todas las columnas excepto la columna de timestamp
# Mantiene la fila más reciente según ts_col
# -------------------------
def dedupe_all_columns(rows, ts_col='ingest_ts', ts_format=None):
    latest = {}
    for row in rows:
        key = tuple((k, v) for k, v in row.items() if k != ts_col)
        ts_val = row.get(ts_col)
        
        # Si es str, lo parseamos; si no, lo usamos tal cual
        if ts_val is None:
            ts = float('-inf')  # Para que siempre se pueda reemplazar
        elif isinstance(ts_val, str):
            ts = datetime.fromisoformat(ts_val) if not ts_format else datetime.strptime(ts_val, ts_format)
        else:
            ts = ts_val  # puede ser int o float

        if key not in latest or ts > latest[key][0]:
            latest[key] = (ts, row)
    return [v[1] for v in latest.values()]


# Calcular métricas de calidad
def quality_metrics(rows, required_cols):
    metrics = {
        "total_records": len(rows),
        "null_counts": {},
        "completeness_pct": {}
    }
    for col in required_cols:
        null_count = sum(1 for r in rows if not r.get(col))
        metrics["null_counts"][col] = null_count
        metrics["completeness_pct"][col] = round((1 - null_count / len(rows)) * 100, 2) if rows else 0
    return metrics

# Guardar métricas como JSON
def save_quality_metrics(metrics, out_path):
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)
    print(f"[OK] Quality metrics guardadas -> {out_path}")
