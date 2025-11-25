from bs4 import BeautifulSoup 

def extract_isbns_from_soup(soup: BeautifulSoup): 
    """ 
    Extrae ISBN10 e ISBN13 de la página de un libro (BeautifulSoup object). 
    
        Args: 
        soup (BeautifulSoup): Objeto BeautifulSoup de la página del libro. 
        
        Returns: 
            tuple: (isbn10, isbn13), ambos pueden ser None si no se encuentran. """
            
    
    isbn10 = None 
    isbn13 = None 
    
    # 1) Buscar en la caja estándar #bookDataBox
    for row in soup.select("#bookDataBox .infoBoxRowItem"): 
            txt = row.get_text(" ", strip=True) 
            if "ISBN" in txt: 
                digits = "".join(c for c in txt if c.isdigit() or c in "Xx ") 
                for p in digits.split():
                    p_clean = p.replace("-", "").strip()
                    if len(p_clean) == 13 and p_clean.isdigit(): 
                        isbn13 = p_clean 
                        if len(p_clean) == 10 and (p_clean.isdigit() or (p_clean[:-1].isdigit() and p_clean[-1] in "Xx")): 
                            isbn10 = p_clean 
    
    # 2) Fallback: buscar cualquier texto que contenga 'ISBN' 
    if not isbn10 and not isbn13: 
        for el in soup.find_all(string=lambda s: s and "ISBN" in s): 
            txt = str(el) 
            digits = "".join(c for c in txt if c.isdigit() or c in "Xx ") 
            for p in digits.split():
                p_clean = p.replace("-", "").strip()
                if len(p_clean) == 13 and p_clean.isdigit() and not isbn13:
                    isbn13 = str(p_clean) 
                if len(p_clean) == 10 and (p_clean.isdigit() or (p_clean[:-1].isdigit() and p_clean[-1] in "Xx")) and not isbn10:
                    isbn10 = str(p_clean)
                        
    return isbn10, isbn13