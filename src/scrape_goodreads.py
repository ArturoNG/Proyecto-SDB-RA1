#!/usr/bin/env python3
import argparse
import requests
import time
import random
import json
import csv
from pathlib import Path
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlencode
from utils_isbn import *

# Carpetas del pipeline
ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "landing"
DOCS = ROOT / "docs"
LANDING.mkdir(parents=True, exist_ok=True)

# Configuración anti-baneo
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101 Firefox/118.0",
]
DEFAULT_HEADERS = {"User-Agent": random.choice(USER_AGENTS)}
SEARCH_URL = "https://www.goodreads.com/search"

# Selectores principales
SELECTORS = {
    "book_links": [
        'a[data-testid="bookTitle"]',
        "a.bookTitle",
        "a[href*='/book/show/']"
    ],
    "author": [
        "a.authorName span",
        'a[data-testid="authorName"]',
        ".authorName"
    ],
    "rating": [
        ".minirating",
        'span[data-testid="rating"]'
    ],
    "isbn": [
        "#bookDataBox .infoBoxRowItem",
        "fallback text search"
    ]
}

# Pausas anti-baneo
PAUSE_SEARCH = (1.2, 3.0)  # entre requests de búsqueda
PAUSE_PAGE = (1.0, 2.5)    # entre páginas
PAUSE_ISBN = (1.0, 2.0)    # entre requests de ISBN/autor

# Helper: peticiones seguras
def safe_get(url: str, headers: dict = None, retries: int = 5, timeout: int = 12):
    headers = headers.copy() if headers else {}
    for attempt in range(retries):
        try:
            headers["User-Agent"] = random.choice(USER_AGENTS)
            r = requests.get(url, headers=headers, timeout=timeout)
            if r.status_code == 200:
                time.sleep(random.uniform(*PAUSE_SEARCH))
                return r
            if r.status_code in (429, 403):
                time.sleep(random.uniform(3, 6) * (attempt + 1))
            else:
                time.sleep(1 + attempt)
        except requests.RequestException:
            time.sleep(1 + attempt)
    raise RuntimeError(f"Failed to fetch after retries: {url}")

# Parse search page
def parse_search_page(html):
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for sel in SELECTORS["book_links"]:
        rows = soup.select(sel)
        if rows:
            break
    results = []
    for a_title in rows:
        title = a_title.get_text(strip=True)
        href = a_title.get("href") or ""
        book_url = urljoin("https://www.goodreads.com", href)

        rating = None
        ratings_count = None
        parent = a_title.find_parent()
        if parent:
            tag = parent.select_one(SELECTORS["rating"][0]) or parent.select_one(SELECTORS["rating"][1])
            if tag:
                text = tag.get_text(" ", strip=True)
                try:
                    rating = float(text.split(" ")[0])
                except Exception:
                    rating = None
                try:
                    rc = text.split("—")[1] if "—" in text else text
                    rc_digits = "".join(ch for ch in rc if ch.isdigit() or ch == ",")
                    ratings_count = int(rc_digits.replace(",", "")) if rc_digits else None
                except Exception:
                    ratings_count = None

        results.append({
            "title": title,
            "author": None,
            "rating": rating,
            "ratings_count": ratings_count,
            "book_url": book_url
        })
    return results

# Extraer ISBN y author
def fetch_isbns_and_author(book_url: str, headers: dict = None):
    try:
        r = safe_get(book_url, headers=headers)
    except Exception:
        return None, None, None

    soup = BeautifulSoup(r.text, "html.parser")

    # Autor
    author = None
    for sel in SELECTORS["author"]:
        a_tag = soup.select_one(sel)
        if a_tag:
            author = a_tag.get_text(strip=True)
            break
    if not author:
        link = soup.find("a", href=lambda h: h and "/author/" in h)
        if link:
            author = link.get_text(strip=True)

    # ISBN
    isbn10, isbn13 = extract_isbns_from_soup(soup)
    return isbn10, isbn13, author

# Guardar JSON
def save_json(data, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"[OK] Saved {len(data)} records -> {out_path}")

# Main
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True)
    parser.add_argument("--max", type=int, default=12)
    parser.add_argument("--user-agent", default=None)
    args = parser.parse_args()

    headers = DEFAULT_HEADERS.copy()
    if args.user_agent:
        headers["User-Agent"] = args.user_agent

    results = []
    page = 1
    while len(results) < args.max:
        params = {"q": args.query, "page": page}
        url = f"{SEARCH_URL}?{urlencode(params)}"
        try:
            r = safe_get(url, headers=headers)
        except Exception as e:
            raise SystemExit(f"Error fetching search page: {e}")

        page_results = parse_search_page(r.text)
        if not page_results:
            break
        results.extend(page_results)
        page += 1
        time.sleep(random.uniform(*PAUSE_PAGE))

    results = results[: args.max]

    # Extraer ISBN y author
    for idx, item in enumerate(results):
        time.sleep(random.uniform(*PAUSE_ISBN))
        try:
            isbn10, isbn13, author = fetch_isbns_and_author(item["book_url"], headers=headers)
        except Exception:
            isbn10, isbn13, author = None, None, None
        item["isbn10"] = isbn10
        item["isbn13"] = isbn13
        item["author"] = author
        item["scrape_date"] = time.strftime("%Y-%m-%d")

    # Guardar JSON
    json_path = LANDING / "goodreads_books.json"
    save_json(results, json_path)

if __name__ == "__main__":
    main()
