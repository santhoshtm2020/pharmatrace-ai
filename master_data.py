from typing import Dict, List

# Our MAH Product Master table (list of dictionaries)
products: List[Dict[str, str]] = [
    {"gtin": "07501200000027", "name": "Amoxicillin 500mg", "country": "US"},
    {"gtin": "08901234567890", "name": "Paracetamol 650mg", "country": "IN"},
]

def get_all_products() -> List[Dict[str, str]]:
    return products

def add_product(gtin: str, name: str, country: str) -> Dict[str, str]:
    new_product = {
        "gtin": gtin.strip(),
        "name": name.strip(),
        "country": country.strip().upper(),
    }
    products.append(new_product)
    return new_product