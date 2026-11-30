from typing import Any, Dict

from google.cloud import bigquery

TABLE_CONFIGS: Dict[str, Dict[str, Any]] = {
    "dim_currencies": {
        "pk": "currency_id",
        "description": "Dimensão de moedas disponíveis no Mercado Livre",
        "fks": [],
        "schema": [
            bigquery.SchemaField(
                "currency_id",
                "STRING",
                mode="REQUIRED",
                description="Código ISO da moeda (ex: ARS, USD)",
            ),
            bigquery.SchemaField(
                "description",
                "STRING",
                mode="NULLABLE",
                description="Nome descritivo da moeda",
            ),
            bigquery.SchemaField(
                "symbol",
                "STRING",
                mode="NULLABLE",
                description="Símbolo monetário",
            ),
            bigquery.SchemaField(
                "decimal_places",
                "INT64",
                mode="NULLABLE",
                description="Quantidade de casas decimais",
            ),
            bigquery.SchemaField(
                "JOB_RUN",
                "DATETIME",
                mode="REQUIRED",
                description="Data e hora da execução do ETL (UTC)",
            ),
        ],
    },
    "dim_items": {
        "pk": "item_id",
        "description": "Dimensão com atributos descritivos das publicações",
        "fks": [],
        "schema": [
            bigquery.SchemaField(
                "item_id",
                "STRING",
                mode="REQUIRED",
                description="Identificador único da publicação no Mercado Livre",
            ),
            bigquery.SchemaField(
                "title",
                "STRING",
                mode="NULLABLE",
                description="Título da publicação",
            ),
            bigquery.SchemaField(
                "condition",
                "STRING",
                mode="NULLABLE",
                description="Condição do produto (filtrado para new)",
            ),
            bigquery.SchemaField(
                "warranty_description",
                "STRING",
                mode="NULLABLE",
                description="Descrição textual da garantia",
            ),
            bigquery.SchemaField(
                "permalink",
                "STRING",
                mode="NULLABLE",
                description="URL pública do anúncio",
            ),
            bigquery.SchemaField(
                "JOB_RUN",
                "DATETIME",
                mode="REQUIRED",
                description="Data e hora da execução do ETL (UTC)",
            ),
        ],
    },
    "dim_sellers": {
        "pk": "seller_id",
        "description": "Dimensão de vendedores das publicações",
        "fks": [],
        "schema": [
            bigquery.SchemaField(
                "seller_id",
                "INT64",
                mode="REQUIRED",
                description="Identificador único do vendedor",
            ),
            bigquery.SchemaField(
                "seller_nickname",
                "STRING",
                mode="NULLABLE",
                description="Apelido público do vendedor",
            ),
            bigquery.SchemaField(
                "power_seller_status",
                "STRING",
                mode="NULLABLE",
                description="Nível MercadoLíder (platinum, gold, silver)",
            ),
            bigquery.SchemaField(
                "JOB_RUN",
                "DATETIME",
                mode="REQUIRED",
                description="Data e hora da execução do ETL (UTC)",
            ),
        ],
    },
    "dim_shipping": {
        "pk": "shipping_id",
        "description": "Dimensão de combinações de métodos e modalidades de envio",
        "fks": [],
        "schema": [
            bigquery.SchemaField(
                "shipping_id",
                "STRING",
                mode="REQUIRED",
                description="Hash MD5 determinístico da combinação de atributos de envio",
            ),
            bigquery.SchemaField(
                "mode",
                "STRING",
                mode="NULLABLE",
                description="Modo de envio (ex: me2, me1, not_specified)",
            ),
            bigquery.SchemaField(
                "logistic_type",
                "STRING",
                mode="NULLABLE",
                description="Tipo logístico (ex: fulfillment, cross_docking, drop_off)",
            ),
            bigquery.SchemaField(
                "free_shipping",
                "BOOL",
                mode="NULLABLE",
                description="Indica se o frete é grátis",
            ),
            bigquery.SchemaField(
                "store_pick_up",
                "BOOL",
                mode="NULLABLE",
                description="Indica se permite retirada em loja/local",
            ),
            bigquery.SchemaField(
                "JOB_RUN",
                "DATETIME",
                mode="REQUIRED",
                description="Data e hora da execução do ETL (UTC)",
            ),
        ],
    },
    "fact_listings": {
        "pk": "item_id",
        "description": "Tabela fato contendo métricas quantitativas, origem e estado das publicações",
        "fks": [
            {"column": "item_id", "ref_table": "dim_items", "ref_column": "item_id"},
            {"column": "seller_id", "ref_table": "dim_sellers", "ref_column": "seller_id"},
            {"column": "shipping_id", "ref_table": "dim_shipping", "ref_column": "shipping_id"},
            {"column": "currency_id", "ref_table": "dim_currencies", "ref_column": "currency_id"},
        ],
        "schema": [
            bigquery.SchemaField(
                "item_id",
                "STRING",
                mode="REQUIRED",
                description="FK para dim_items e PK da publicação",
            ),
            bigquery.SchemaField(
                "seller_id",
                "INT64",
                mode="NULLABLE",
                description="FK para dim_sellers",
            ),
            bigquery.SchemaField(
                "shipping_id",
                "STRING",
                mode="REQUIRED",
                description="FK para dim_shipping",
            ),
            bigquery.SchemaField(
                "currency_id",
                "STRING",
                mode="REQUIRED",
                description="FK para dim_currencies",
            ),
            bigquery.SchemaField(
                "price_local",
                "FLOAT64",
                mode="NULLABLE",
                description="Preço original na moeda da publicação (NULL se ausente/inválido)",
            ),
            bigquery.SchemaField(
                "price_usd",
                "FLOAT64",
                mode="NULLABLE",
                description="Preço convertido para USD via /currency_conversions (NULL se ausente)",
            ),
            bigquery.SchemaField(
                "exchange_rate",
                "FLOAT64",
                mode="NULLABLE",
                description="Taxa de câmbio aplicada na conversão (NULL se indisponível)",
            ),
            bigquery.SchemaField(
                "sold_quantity",
                "INT64",
                mode="NULLABLE",
                description="Quantidade vendida reportada pela API (valor referencial; NULL se omitido)",
            ),
            bigquery.SchemaField(
                "available_quantity",
                "INT64",
                mode="NULLABLE",
                description="Quantidade disponível em estoque (NULL se omitido)",
            ),
            bigquery.SchemaField(
                "has_warranty",
                "BOOL",
                mode="NULLABLE",
                description="Tri-state: TRUE (com garantia), FALSE (sem garantia explícita), NULL (desconhecido)",
            ),
            bigquery.SchemaField(
                "data_source",
                "STRING",
                mode="REQUIRED",
                description="Origem dos dados: MOCK ou MELI_API",
            ),
            bigquery.SchemaField(
                "is_active",
                "BOOL",
                mode="REQUIRED",
                description="Indica se o anúncio estava ativo na última execução do ETL para a mesma origem",
            ),
            bigquery.SchemaField(
                "JOB_RUN",
                "DATETIME",
                mode="REQUIRED",
                description="Data e hora da execução do ETL (UTC)",
            ),
        ],
    },
}