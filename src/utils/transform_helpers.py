import hashlib
from typing import Any, Dict, Optional, Tuple

NO_WARRANTY_TERMS = (
    "sin garantía",
    "sin garantia",
    "no tiene",
    "sem garantia",
    "no warranty",
)

UNKNOWN_WARRANTY_VALUES = {"none", "null", "n/a"}


def extract_warranty(
    item_detail: Optional[Dict[str, Any]],
) -> Tuple[Optional[bool], Optional[str]]:
    """ Retorna:
        - (True, descricao): anúncio informa garantia válida.
        - (False, descricao): anúncio declara explicitamente ausência de garantia.
        - (None, None): detalhe ausente ou sem informação de garantia (desconhecido).
    """
    if not item_detail:
        return None, None

    warranty_text = item_detail.get("warranty")
    sale_terms = item_detail.get("sale_terms") or []

    warranty_type: Optional[str] = None
    warranty_time: Optional[str] = None

    for term in sale_terms:
        term_id = term.get("id")
        if term_id == "WARRANTY_TYPE":
            warranty_type = term.get("value_name")
        elif term_id == "WARRANTY_TIME":
            warranty_time = term.get("value_name")

    if not warranty_text and (warranty_type or warranty_time):
        parts = [str(p).strip() for p in (warranty_type, warranty_time) if p and str(p).strip()]
        warranty_text = " - ".join(parts)

    cleaned = str(warranty_text).strip() if warranty_text is not None else ""
    if not cleaned or cleaned.lower() in UNKNOWN_WARRANTY_VALUES:
        return None, None

    if any(term in cleaned.lower() for term in NO_WARRANTY_TERMS):
        return False, cleaned

    return True, cleaned


def generate_shipping_id(
    mode: str,
    logistic_type: str,
    free_shipping: bool,
    store_pick_up: bool,
) -> str:
    """Gera uma chave determinística (MD5) para a dimensão de envio."""
    raw_key = f"{mode}|{logistic_type}|{free_shipping}|{store_pick_up}"
    return hashlib.md5(raw_key.encode("utf-8")).hexdigest()