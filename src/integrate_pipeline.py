#!/usr/bin/env python3
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

# Carpeta landing, docs y standard
ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "landing"
DOCS = ROOT / "docs"
STANDARD = ROOT / "standard"
DOCS.mkdir(parents=True, exist_ok=True)       # Para quality_metrics.json y schema.md
STANDARD.mkdir(parents=True, exist_ok=True)  # Para parquet files

# --- Helper Functions ---

def load_landing_files():
    dfs = []
    for file in LANDING.glob("*"):
        if file.suffix.lower() == ".json":
            df = pd.read_json(file, encoding="utf-8")
        elif file.suffix.lower() == ".csv":
            df = pd.read_csv(file, encoding="utf-8", dtype=str)
        else:
            continue
        df.columns = [c.strip().lower() for c in df.columns]
        df['source_name'] = file.stem
        df['source_file'] = file.name
        df['row_number'] = df.index
        df['ingestion_ts'] = datetime.now(timezone.utc).isoformat()
        dfs.append(df)
    return dfs

def normalize_text(s):
    if pd.isna(s):
        return None
    return str(s).strip().lower()

def iso_date(s):
    if not s or str(s).lower() in ["nan", "none"]:
        return None
    try:
        return pd.to_datetime(s, errors='coerce').strftime("%Y-%m-%d")
    except Exception:
        return None

def normalize_language(lang):
    if not lang or str(lang).lower() in ["nan", "none"]:
        return None
    return str(lang).replace("_", "-").lower()

def normalize_currency(curr):
    if not curr or str(curr).lower() in ["nan", "none"]:
        return None
    curr = str(curr).upper()
    if curr in ["USD","EUR","GBP","JPY","BRL"]:
        return curr
    return None

def safe_str(s):
    if pd.isna(s):
        return None
    s = str(s).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s

def clean_isbn(isbn):
    if not isbn or pd.isna(isbn):
        return None
    return isbn.replace("-", "").strip()

# --- Fusionar title y subtitle ---
def merge_title_subtitle(row):
    title = safe_str(row.get('title')) or ""
    subtitle = safe_str(row.get('subtitle')) or ""
    if subtitle:
        full_title = f"{title}: {subtitle}"
    else:
        full_title = title
    return full_title.strip()

# --- Consolidación de duplicados ---
def consolidate_duplicates(df):
    grouped = []
    for merge_key, group in df.groupby("merge_key"):
        if "ts_ultima_actualizacion" not in group.columns:
            group["ts_ultima_actualizacion"] = datetime.now(timezone.utc).isoformat()
        group = group.sort_values(
            by=["fuente_ganadora", "ts_ultima_actualizacion"],
            ascending=[True, False]
        )
        base = group.iloc[0].to_dict()
        for _, row in group.iterrows():
            for col in [
                "isbn10", "isbn13", "editorial", "precio", "moneda",
                "anio_publicacion", "fecha_publicacion", "idioma",
                "paginas", "formato"
            ]:
                if not base.get(col) and row.get(col):
                    base[col] = row[col]
                    base[f"source_{col}"] = row.get("fuente_ganadora")
            for col in ["autores", "categoria"]:
                vals = base.get(col) or []
                new_vals = row.get(col) or []
                if isinstance(vals, list) and isinstance(new_vals, list):
                    merged = list(set(vals + new_vals))
                    base[col] = merged
                    base[f"source_{col}"] = row.get("fuente_ganadora")
        grouped.append(base)
    return pd.DataFrame(grouped)

# --- Generar book_id definitivo ---
def generate_final_book_id(row):
    if row.get("isbn13"):
        return row["isbn13"]
    if row.get("isbn10"):
        return row["isbn10"]
    return hashlib.sha256(f"{normalize_text(row['titulo'])}|{normalize_text(row['autor_principal'])}".encode('utf-8')).hexdigest()[:16]

# --- Generar schema.md a partir de dim_book ---
def generate_schema(df, path: Path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Schema dim_book\n\n")
        f.write("| Column | Data Type | Nulls | Unique |\n")
        f.write("|--------|-----------|-------|--------|\n")
        for col in df.columns:
            dtype = str(df[col].dtype)
            nulls = df[col].isnull().sum()
            # Convertir listas a strings antes de contar únicos
            if df[col].apply(lambda x: isinstance(x, list)).any():
                unique = df[col].apply(lambda x: str(x) if isinstance(x, list) else x).nunique(dropna=True)
            else:
                unique = df[col].nunique(dropna=True)
            f.write(f"| {col} | {dtype} | {nulls} | {unique} |\n")

# --- Main Pipeline ---
def main():
    print("DEBUG: Archivos en landing:", list(LANDING.glob("*")))
    dfs = load_landing_files()
    print("DEBUG: Número de dataframes cargados:", len(dfs))
    for d in dfs:
        print("DEBUG: columnas:", d.columns.tolist(), "filas:", len(d))

    all_rows = []
    detail_rows = []

    for df in dfs:
        for idx, row in df.iterrows():
            title = merge_title_subtitle(row)
            author = safe_str(row.get('author'))
            publisher = safe_str(row.get('publisher'))
            fecha = iso_date(row.get('pub_date') or row.get('publication_date'))
            language = normalize_language(row.get('language'))
            price = safe_str(row.get('price_amount'))
            currency = normalize_currency(safe_str(row.get('price_currency')))
            isbn10 = clean_isbn(safe_str(row.get('isbn10')))
            isbn13 = clean_isbn(safe_str(row.get('isbn13')))

            # Merge key temporal
            if isbn13:
                merge_key = isbn13
            elif isbn10:
                merge_key = isbn10
            else:
                merge_key = hashlib.sha256(f"{normalize_text(title)}|{normalize_text(author)}".encode('utf-8')).hexdigest()[:16]

            authors_raw = row.get('authors')
            if pd.isna(authors_raw):
                autores_list = []
            elif isinstance(authors_raw, str):
                autores_list = [a.strip() for a in authors_raw.split(";") if a.strip()]
            else:
                autores_list = [str(authors_raw).strip()]

            categories_raw = row.get('categories')
            if pd.isna(categories_raw):
                categorias_list = []
            elif isinstance(categories_raw, str):
                categorias_list = [c.strip() for c in categories_raw.split(";") if c.strip()]
            else:
                categorias_list = [str(categories_raw).strip()]

            flags = {
                "valid_title": bool(title),
                "valid_author": bool(author),
                "valid_isbn": bool(isbn13) or bool(isbn10)
            }

            detail_rows.append({
                "source_id": idx,
                "source_name": row.get("source_name"),
                "source_file": row.get("source_file"),
                "row_number": row.get("row_number"),
                "book_id_candidato": merge_key,
                "campos_originales": json.dumps({k: row.get(k) for k in row.index}, ensure_ascii=False),
                "flags_validacion": flags,
                "ingestion_ts": row.get("ingestion_ts")
            })

            if flags["valid_title"] and (flags["valid_author"] or row.get("source_name") != "goodreads_books"):
                all_rows.append({
                    "merge_key": merge_key,
                    "titulo": title,
                    "titulo_normalizado": normalize_text(title),
                    "autor_principal": author,
                    "autores": autores_list,
                    "fuente_ganadora": row.get("source_name"),
                    "editorial": publisher,
                    "anio_publicacion": pd.to_datetime(fecha, errors='coerce').year if fecha else None,
                    "fecha_publicacion": fecha,
                    "idioma": language,
                    "isbn10": isbn10,
                    "isbn13": isbn13,
                    "paginas": row.get("pages"),
                    "formato": row.get("format"),
                    "categoria": categorias_list,
                    "precio": price,
                    "moneda": currency,
                    "ts_ultima_actualizacion": row.get("ingestion_ts")
                })

    df_all = pd.DataFrame(all_rows)
    df_detail = pd.DataFrame(detail_rows)

    if not df_all.empty:
        df_dim = consolidate_duplicates(df_all)
        df_dim['book_id'] = df_dim.apply(generate_final_book_id, axis=1)
    else:
        df_dim = pd.DataFrame()

    # Guardar parquet en standard/
    df_dim.to_parquet(STANDARD / "dim_book.parquet", index=False)
    df_detail.to_parquet(STANDARD / "book_source_detail.parquet", index=False)

    # Guardar metrics en docs/
    metrics = {
        "percent_valid_rows": round(len(df_dim)/len(df_detail)*100,2) if len(df_detail)>0 else 0,
        "duplicates_found": len(df_detail) - len(df_dim),
        "nulls_by_column": df_dim.isnull().sum().to_dict(),
        "rows_by_source": df_detail['source_name'].value_counts().to_dict()
    }
    with open(DOCS / "quality_metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=2)

    # Generar schema.md en docs/
    if not df_dim.empty:
        generate_schema(df_dim, DOCS / "schema.md")

    print("[OK] Pipeline completado. Parquet en standard/, metrics y schema en docs/")

if __name__ == "__main__":
    main()
