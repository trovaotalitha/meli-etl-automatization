# Para uso sem o access_token da https://api.mercadolibre.com/sites/MLA/
import random
from typing import Any, Dict, List, Optional


def generate_mock_raw_data(
    total_items: int = 250,
    seed: int = 42,
) -> Dict[str, Any]:
    """Gera massa sintética determinística no contrato JSON das APIs do Mercado Livre (MLA).

    Inclui intencionalmente cenários de borda (preço ausente, sold_quantity omitido,
    garantia em sale_terms, ausência explícita e garantia desconhecida) para exercitar
    o tratamento de NULL e tri-state no MeliTransformer.
    """
    rng = random.Random(seed)

    models = [
        ("Samsung Galaxy S24 128GB", 820, 950),
        ("Samsung Galaxy S24 256GB", 890, 1050),
        ("Samsung Galaxy S24+ 256GB", 1020, 1180),
        ("Samsung Galaxy S24+ 512GB", 1150, 1300),
        ("Samsung Galaxy S24 Ultra 256GB", 1280, 1480),
        ("Samsung Galaxy S24 Ultra 512GB", 1420, 1650),
    ]
    colors = [
        "Negro Phantom",
        "Gris Mármol",
        "Violeta Cobalto",
        "Amarillo Ámbar",
        "Titanio",
    ]

    sellers = [
        {
            "id": 100000 + i,
            "nickname": (
                f"TECH_STORE_AR_{i:02d}" if i <= 10 else f"CELULARES_MLA_{i:02d}"
            ),
            "seller_reputation": {
                "power_seller_status": (
                    "platinum"
                    if i <= 8
                    else ("gold" if i <= 18 else ("silver" if i <= 25 else None))
                )
            },
        }
        for i in range(1, 36)
    ]
    seller_weights = [12 if i <= 5 else (6 if i <= 15 else 2) for i in range(1, 36)]

    shipping_profiles = [
        {
            "mode": "me2",
            "logistic_type": "fulfillment",
            "free_shipping": True,
            "store_pick_up": False,
        },
        {
            "mode": "me2",
            "logistic_type": "cross_docking",
            "free_shipping": True,
            "store_pick_up": False,
        },
        {
            "mode": "me2",
            "logistic_type": "xd_drop_off",
            "free_shipping": True,
            "store_pick_up": False,
        },
        {
            "mode": "me2",
            "logistic_type": "drop_off",
            "free_shipping": True,
            "store_pick_up": True,
        },
        {
            "mode": "me2",
            "logistic_type": "drop_off",
            "free_shipping": False,
            "store_pick_up": True,
        },
        {
            "mode": "me1",
            "logistic_type": "default",
            "free_shipping": False,
            "store_pick_up": False,
        },
        {
            "mode": "not_specified",
            "logistic_type": "not_specified",
            "free_shipping": False,
            "store_pick_up": True,
        },
    ]
    shipping_weights = [35, 22, 18, 10, 7, 5, 3]

    # Perfis de garantia cobrindo os 3 estados (True via warranty, True via sale_terms, False, None)
    warranty_scenarios: List[Dict[str, Any]] = [
        {
            "warranty": "Garantía de fábrica: 12 meses",
            "sale_terms": [
                {"id": "WARRANTY_TYPE", "value_name": "Garantía de fábrica"},
                {"id": "WARRANTY_TIME", "value_name": "12 meses"},
            ],
        },
        {
            "warranty": "Garantía de fábrica: 6 meses",
            "sale_terms": [
                {"id": "WARRANTY_TYPE", "value_name": "Garantía de fábrica"},
                {"id": "WARRANTY_TIME", "value_name": "6 meses"},
            ],
        },
        {
            # Garantia presente apenas em sale_terms (warranty=None)
            "warranty": None,
            "sale_terms": [
                {"id": "WARRANTY_TYPE", "value_name": "Garantía del vendedor"},
                {"id": "WARRANTY_TIME", "value_name": "6 meses"},
            ],
        },
        {
            "warranty": "Garantía del vendedor: 3 meses",
            "sale_terms": [
                {"id": "WARRANTY_TYPE", "value_name": "Garantía del vendedor"},
                {"id": "WARRANTY_TIME", "value_name": "3 meses"},
            ],
        },
        {
            # Ausência explícita de garantia -> has_warranty = False
            "warranty": "Sin garantía",
            "sale_terms": [
                {"id": "WARRANTY_TYPE", "value_name": "Sin garantía"},
            ],
        },
        {
            # Sem informação -> has_warranty = None (desconhecido / tri-state)
            "warranty": None,
            "sale_terms": [],
        },
    ]
    warranty_weights = [40, 15, 12, 10, 13, 10]

    ars_to_usd_rate = 0.00095  # ~1052.63 ARS por USD
    search_results: List[Dict[str, Any]] = []
    items_details: List[Dict[str, Any]] = []

    for idx in range(1, total_items + 1):
        item_id = f"MLA{1400000000 + idx}"
        model_name, min_usd, max_usd = rng.choice(models)
        color = rng.choice(colors)
        title = f"{model_name} {color} Dual SIM"
        permalink = f"https://articulo.mercadolibre.com.ar/{item_id}"

        seller = rng.choices(sellers, weights=seller_weights, k=1)[0]
        shipping = dict(rng.choices(shipping_profiles, weights=shipping_weights, k=1)[0])
        warranty_profile = rng.choices(warranty_scenarios, weights=warranty_weights, k=1)[0]

        currency_id = "ARS" if rng.random() < 0.85 else "USD"
        base_usd_price = round(rng.uniform(min_usd, max_usd), 2)

        # ~2% dos anúncios simulam preço ausente (NULL em vez de 0.0)
        price_local: Optional[float]
        if rng.random() < 0.02:
            price_local = None
        else:
            price_local = (
                round(base_usd_price / ars_to_usd_rate, 2)
                if currency_id == "ARS"
                else base_usd_price
            )

        # ~10% dos anúncios simulam omissão de sold_quantity pela API pública
        rep = seller["seller_reputation"]["power_seller_status"]
        sold_qty: Optional[int]
        if rng.random() < 0.10:
            sold_qty = None
        elif rep == "platinum":
            sold_qty = rng.randint(15, 180)
        elif rep == "gold":
            sold_qty = rng.randint(5, 60)
        else:
            sold_qty = rng.randint(0, 20)

        avail_qty = rng.randint(1, 50)

        search_results.append(
            {
                "id": item_id,
                "title": title,
                "price": price_local,
                "currency_id": currency_id,
                "condition": "new",
                "permalink": permalink,
                "sold_quantity": sold_qty,
                "available_quantity": avail_qty,
                "seller": seller,
                "shipping": shipping,
            }
        )

        # Contrato completo do endpoint /items (incluindo price, currency_id, shipping e sale_terms)
        items_details.append(
            {
                "id": item_id,
                "title": title,
                "price": price_local,
                "currency_id": currency_id,
                "condition": "new",
                "permalink": permalink,
                "seller_id": seller["id"],
                "shipping": shipping,
                "warranty": warranty_profile["warranty"],
                "sale_terms": warranty_profile["sale_terms"],
                "sold_quantity": sold_qty,
                "available_quantity": avail_qty,
            }
        )

    return {
        "search_results": search_results,
        "items_details": items_details,
        "currencies": [
            {
                "id": "ARS",
                "description": "Peso argentino",
                "symbol": "$",
                "decimal_places": 2,
            },
            {
                "id": "USD",
                "description": "Dólar",
                "symbol": "US$",
                "decimal_places": 2,
            },
            {
                "id": "BRL",
                "description": "Real",
                "symbol": "R$",
                "decimal_places": 2,
            },
        ],
        "conversions": {"ARS": ars_to_usd_rate, "USD": 1.0},
    }