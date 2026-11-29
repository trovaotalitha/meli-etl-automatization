import hashlib
from typing import Any, Dict, Optional, Tuple


def extract_warranty(item_detail: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Extrai flag booleana e descrição da garantia a partir de warranty e sale_terms."""
    warranty_text = item_detail.get("warranty")
    sale_terms = item_detail.get("sale_terms") or []

    warranty_type = None
    warranty_time = None

    for term in sale_terms:
        term_id = term.get("id")
        if term_id == "WARRANTY_TYPE":
            warranty_type = term.get("value_name")
        elif term_id == "WARRANTY_TIME":
            warranty_time = term.get("value_name")

    if not warranty_text and (warranty_type or warranty_time):
        parts = [p for p in (warranty_type, warranty_time) if p]
        warranty_text = " - ".join(parts)

    if not warranty_text:
        return False, None

    normalized = str(warranty_text).strip().lower()
    no_warranty_terms = ("sin garantía", "sin garantia", "no tiene", "none")
    if any(term in normalized for term in no_warranty_terms):
        return False, str(warranty_text).strip()

    return True, str(warranty_text).strip()


def generate_shipping_id(
    mode: str,
    logistic_type: str,
    free_shipping: bool,
    store_pick_up: bool,
) -> str:
    """Gera uma chave determinística (MD5) para a dimensão de envio."""
    raw_key = f"{mode}|{logistic_type}|{free_shipping}|{store_pick_up}"
    return hashlib.md5(raw_key.encode("utf-8")).hexdigest()