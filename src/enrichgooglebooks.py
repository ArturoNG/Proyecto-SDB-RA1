#!/usr/bin/env python3
import argparse
import os
import json
import csv
import requests  # pyright: ignore[reportMissingModuleSource]
import random
from time import sleep
from pathlib import Path
import pandas as pd
from utils_quality import *

# Carpeta docs para métricas y logs
ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
DOCS.mkdir(parents=True, exist_ok=True)

# Funciones Google Books
def query_google_books(query, api_key=None, max_results=5):
    url = "https://www.googleapis.com/books/v1/volumes"
    params = {"q": query, "maxResults": max_results}
    if api_key:
        params["key"] = api_key
    r = requests.get(url, params=params, timeout=10)
    r.raise_for_status()
    return r.json()

def pick_volume(res_json):
    items = res_json.get("items")
    if items:
        return items[0]
    return None

def extract_fields(item):
    if not item:
        return {
            'gb_id': None,
            'title': None,
            'subtitle': None,
            'author': None,
            'publisher': None,
            'pub_date': None,
            'language': None,
            'categories': None,
            'isbn13': None,
            'isbn10': None,
            'price_amount': None,
            'price_currency': None,
            'pages': None,
            'format': None
        }

    info = item.get('volumeInfo', {})
    gb_id = item.get('id')
    title = info.get('title')
    subtitle = info.get('subtitle')

    # CAMBIADO authors → author
    author = info.get('authors')
    if isinstance(author, list):
        author = "; ".join(author)

    publisher = info.get('publisher')

    pub_date = info.get('publishedDate')
    pub_date_norm = None
    if pub_date:
        try:
            pub_date_norm = pd.to_datetime(pub_date, errors='coerce').strftime("%Y-%m-%d")
        except Exception:
            pub_date_norm = None

    language = (
    info.get('language') or
    (info.get('languages')[0] if isinstance(info.get('languages'), list) else None) or
    info.get('mainLanguage') or
    info.get('publishedLanguage')
)
    language_norm = language.lower() if language else None

    categories = info.get('categories')
    if isinstance(categories, list):
        categories = "; ".join(categories)

    isbn10 = None
    isbn13 = None
    for id_obj in info.get("industryIdentifiers", []):
        if id_obj.get("type") == "ISBN_13":
            isbn13 = id_obj.get("identifier")
        elif id_obj.get("type") == "ISBN_10":
            isbn10 = id_obj.get("identifier")

    price_amount = None
    price_currency = None
    si = item.get('saleInfo', {})
    for key in ('retailPrice', 'listPrice'):
        if si.get(key):
            p = si[key]
            price_amount = p.get('amount')
            price_currency = p.get('currencyCode')
            if price_currency:
                price_currency = price_currency.upper()
            break

    pages = info.get('pageCount')

    format_ = None
    if info.get('printType'):
        format_ = info.get('printType')
    if info.get('dimensions'):
        format_ = "Hardcover" if "height" in info['dimensions'] else format_

    return {
        'gb_id': gb_id,
        'title': title,
        'subtitle': subtitle,
        'author': author,
        'publisher': publisher,
        'pub_date': pub_date_norm,
        'language': language_norm,
        'categories': categories,
        'isbn13': isbn13,
        'isbn10': isbn10,
        'price_amount': price_amount,
        'price_currency': price_currency,
        'pages': pages,
        'format': format_
    }

# Función principal
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--in', dest='infile', required=True, help="JSON de Goodreads")
    parser.add_argument('--out', required=True, help="CSV de salida")
    parser.add_argument('--api-key', default=os.environ.get('GOOGLE_API_KEY'), help="API Key de Google Books")
    args = parser.parse_args()

    with open(args.infile, 'r', encoding='utf-8') as f:
        goodreads = json.load(f)

    rows = []
    missing_books = []

    for idx, rec in enumerate(goodreads):
        isbn13 = rec.get('isbn13')
        isbn10 = rec.get('isbn10')
        item = None

        print(f"[INFO] Procesando libro {idx+1}/{len(goodreads)}: {rec.get('title')}")

        # Buscar por ISBN13
        if isbn13:
            try:
                res = query_google_books(f'isbn:{isbn13}', api_key=args.api_key)
                item = pick_volume(res)
            except Exception as e:
                print(f"[WARN] Error buscando ISBN13 {isbn13}: {e}")

        # Buscar por ISBN10
        if isbn10:
            try:
                res = query_google_books(f'isbn:{isbn10}', api_key=args.api_key)
                item2 = pick_volume(res)
                if item2:
                    if not item:
                        item = item2
                    else:
                        vol_info = item.get('volumeInfo', {})
                        vol_info2 = item2.get('volumeInfo', {})
                        ids = vol_info.get('industryIdentifiers', []) + vol_info2.get('industryIdentifiers', [])
                        vol_info['industryIdentifiers'] = ids
                        item['volumeInfo'] = vol_info
            except Exception as e:
                print(f"[WARN] Error buscando ISBN10 {isbn10}: {e}")

        # FALLBACK por título y autor (del JSON de Goodreads)
        if item is None:
            query = f'intitle:{rec.get("title")}+inauthor:{rec.get("author")}'
            try:
                res = query_google_books(query, api_key=args.api_key)
                item = pick_volume(res)
            except Exception as e:
                print(f"[WARN] Error buscando por título/autor: {e}")

        out = extract_fields(item)
        out['goodreads_index'] = idx

        # CAMBIADO authors → author
        if not out['title'] and not out['isbn13'] and not out['author']:
            missing_books.append(rec)

        rows.append(out)
        sleep(random.uniform(1.0, 2.0))

    if missing_books:
        print(f"[WARN] {len(missing_books)} libros no encontrados en Google Books:")
        for b in missing_books:
            print(" - ", b.get("title"), b.get("isbn13"))

    rows = normalize_columns(rows)
    rows = dedupe_all_columns(rows, ts_col='goodreads_index')

    # CAMBIADO authors → author
    fieldnames = [
        'gb_id','title','subtitle','author','publisher','pub_date',
        'language','categories','isbn13','isbn10',
        'price_amount','price_currency','pages','format','goodreads_index'
    ]

    with open(args.out, 'w', encoding='utf-8', newline='') as csvf:
        writer = csv.DictWriter(csvf, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

    print(f"[OK] Guardado CSV con {len(rows)} filas -> {args.out}")

if __name__ == '__main__':
    main()
