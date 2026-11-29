from typing import Any, Dict

from google.cloud import bigquery

TABLE_CONFIGS: Dict[str, Dict[str, Any]] = {
    "dim_currencies": {
        "pk": "currency_id",
        "schema": [
            bigquery.SchemaField("currency_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("description", "STRING"),
            bigquery.SchemaField("symbol", "STRING"),
            bigquery.SchemaField("decimal_places", "INT64"),
            bigquery.SchemaField("JOB_RUN", "DATETIME", mode="REQUIRED"),
        ],
    },
    "dim_items": {
        "pk": "item_id",
        "schema": [
            bigquery.SchemaField("item_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("title", "STRING"),
            bigquery.SchemaField("condition", "STRING"),
            bigquery.SchemaField("warranty_description", "STRING"),
            bigquery.SchemaField("permalink", "STRING"),
            bigquery.SchemaField("JOB_RUN", "DATETIME", mode="REQUIRED"),
        ],
    },
    "dim_sellers": {
        "pk": "seller_id",
        "schema": [
            bigquery.SchemaField("seller_id", "INT64", mode="REQUIRED"),
            bigquery.SchemaField("seller_nickname", "STRING"),
            bigquery.SchemaField("power_seller_status", "STRING"),
            bigquery.SchemaField("JOB_RUN", "DATETIME", mode="REQUIRED"),
        ],
    },
    "dim_shipping": {
        "pk": "shipping_id",
        "schema": [
            bigquery.SchemaField("shipping_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("mode", "STRING"),
            bigquery.SchemaField("logistic_type", "STRING"),
            bigquery.SchemaField("free_shipping", "BOOL"),
            bigquery.SchemaField("store_pick_up", "BOOL"),
            bigquery.SchemaField("JOB_RUN", "DATETIME", mode="REQUIRED"),
        ],
    },
    "fact_listings": {
        "pk": "item_id",
        "schema": [
            bigquery.SchemaField("item_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("seller_id", "INT64"),
            bigquery.SchemaField("shipping_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("currency_id", "STRING", mode="REQUIRED"),
            bigquery.SchemaField("price_local", "FLOAT64"),
            bigquery.SchemaField("price_usd", "FLOAT64"),
            bigquery.SchemaField("exchange_rate", "FLOAT64"),
            bigquery.SchemaField("sold_quantity", "INT64"),
            bigquery.SchemaField("available_quantity", "INT64"),
            bigquery.SchemaField("has_warranty", "BOOL"),
            bigquery.SchemaField("JOB_RUN", "DATETIME", mode="REQUIRED"),
        ],
    },
}