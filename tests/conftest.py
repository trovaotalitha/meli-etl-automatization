from datetime import datetime
from typing import Any, Dict

import pytest


@pytest.fixture
def sample_config() -> Dict[str, Any]:
    return {
        "api": {
            "base_url": "https://api.mercadolibre.com",
            "site_id": "MLA",
            "endpoints": {
                "search": "/sites/{site_id}/search",
                "items": "/items",
                "currencies": "/currencies",
                "currency_conversions": "/currency_conversions/search",
            },
            "timeout_seconds": 10,
            "max_retries": 2,
        },
        "extraction": {
            "search_query": "Samsung Galaxy S24",
            "condition": "new",
            "pagination_limit": 2,
            "max_records": 4,
            "items_multiget_batch": 2,
            "target_currency": "USD",
        },
        "bigquery": {
            "dataset_id": "meli_etl_test",
            "staging_suffix": "_stg",
        },
    }


@pytest.fixture
def job_run() -> datetime:
    return datetime(2026, 11, 29, 20, 0, 0)


@pytest.fixture
def sample_raw_data() -> Dict[str, Any]:
    return {
        "search_results": [
            {
                "id": "MLA1",
                "title": "Samsung Galaxy S24 256GB",
                "price": 1000000.0,
                "currency_id": "ARS",
                "condition": "new",
                "permalink": "https://articulo.mercadolibre.com.ar/MLA1",
                "sold_quantity": 5,
                "available_quantity": 10,
                "seller": {
                    "id": 101,
                    "nickname": "SELLER_ONE",
                    "seller_reputation": {"power_seller_status": "platinum"},
                },
                "shipping": {
                    "mode": "me2",
                    "logistic_type": "fulfillment",
                    "free_shipping": True,
                    "store_pick_up": False,
                },
            },
            {
                "id": "MLA2",
                "title": "Samsung Galaxy S24 Ultra",
                "price": 1200.0,
                "currency_id": "USD",
                "condition": "new",
                "permalink": "https://articulo.mercadolibre.com.ar/MLA2",
                "seller": {"id": 101, "nickname": "SELLER_ONE"},
                "shipping": {
                    "mode": "me2",
                    "logistic_type": "drop_off",
                    "free_shipping": False,
                    "local_pick_up": True,
                },
            },
        ],
        "items_details": [
            {
                "id": "MLA1",
                "condition": "new",
                "warranty": "Garantía de fábrica: 12 meses",
                "sold_quantity": 7,
                "available_quantity": 8,
            },
            {
                "id": "MLA2",
                "condition": "new",
                "warranty": "Sin garantía",
                "sold_quantity": None,
                "available_quantity": None,
            },
        ],
        "currencies": [
            {"id": "ARS", "description": "Peso argentino", "symbol": "$", "decimal_places": 2},
            {"id": "USD", "description": "Dólar", "symbol": "US$", "decimal_places": 2},
        ],
        "conversions": {"ARS": 0.001, "USD": 1.0},
    }