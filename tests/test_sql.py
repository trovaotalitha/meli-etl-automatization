import re
from datetime import datetime
from pathlib import Path

import duckdb
import pandas as pd

from src.services.transform import MeliTransformer

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _split_sql_statements(sql_text: str):
    cleaned_lines = [
        line for line in sql_text.splitlines() if not line.strip().startswith("--")
    ]
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def _adapt_bq_to_duckdb(query: str) -> str:
    """Adapta funções específicas do BigQuery para executar a query real em DuckDB."""
    adapted = re.sub(r"`SEU_PROJETO_GCP\.meli_etl\.(\w+)`", r"\1", query)
    adapted = re.sub(
        r"COUNTIF\(([^)]+)\)",
        r"COUNT(*) FILTER (WHERE \1)",
        adapted,
    )
    adapted = re.sub(
        r"APPROX_QUANTILES\(([^,]+),\s*2\)\[SAFE_OFFSET\(1\)\]",
        r"MEDIAN(\1)",
        adapted,
    )
    return adapted


def test_sql_files_have_no_hardcoded_project_id():
    for filename in ("ddl.sql", "business_queries.sql"):
        content = (SQL_DIR / filename).read_text(encoding="utf-8")
        assert "pgcaifsp" not in content
        assert "SEU_PROJETO_GCP" in content


def test_business_queries_execute_accurately_in_duckdb():
    sql_text = (SQL_DIR / "business_queries.sql").read_text(encoding="utf-8")
    queries = _split_sql_statements(sql_text)
    assert len(queries) == 5
    for q in queries:
        assert "MAX(JOB_RUN)" in q

    # Execução 1 (antiga) + Execução 2 (atual) para provar que MAX(JOB_RUN) não mistura execuções
    old_run = datetime(2026, 11, 29, 10, 0, 0)
    new_run = datetime(2026, 11, 30, 10, 0, 0)

    raw_old = {
        "search_results": [
            {
                "id": "MLA_OLD",
                "title": "Samsung Galaxy S24 Antigo",
                "price": 500.0,
                "currency_id": "USD",
                "condition": "new",
                "seller": {"id": 999, "nickname": "OLD_SELLER"},
                "shipping": {"mode": "me2", "logistic_type": "drop_off", "free_shipping": False},
            }
        ],
        "items_details": [
            {"id": "MLA_OLD", "condition": "new", "warranty": "Sin garantía", "sold_quantity": 500}
        ],
        "currencies": [{"id": "USD", "description": "Dólar", "symbol": "US$", "decimal_places": 2}],
        "conversions": {"USD": 1.0},
    }

    raw_new = {
        "search_results": [
            {
                "id": "MLA1",
                "title": "Samsung Galaxy S24 128GB",
                "price": 900.0,
                "currency_id": "USD",
                "condition": "new",
                "seller": {"id": 101, "nickname": "SELLER_A"},
                "shipping": {"mode": "me2", "logistic_type": "fulfillment", "free_shipping": True},
            },
            {
                "id": "MLA2",
                "title": "Samsung Galaxy S24 256GB",
                "price": 1000.0,
                "currency_id": "USD",
                "condition": "new",
                "seller": {"id": 101, "nickname": "SELLER_A"},
                "shipping": {"mode": "me2", "logistic_type": "fulfillment", "free_shipping": True},
            },
            {
                "id": "MLA3",
                "title": "Samsung Galaxy S24 Ultra",
                "price": None,  # preço ausente -> NULL (não pode virar 0.0)
                "currency_id": "USD",
                "condition": "new",
                "seller": {"id": 202, "nickname": "SELLER_B"},
                "shipping": {"mode": "me1", "logistic_type": "default", "free_shipping": False},
            },
        ],
        "items_details": [
            {"id": "MLA1", "condition": "new", "warranty": "Garantía de fábrica: 12 meses", "sold_quantity": 10},
            {"id": "MLA2", "condition": "new", "warranty": "Sin garantía", "sold_quantity": None},
            {"id": "MLA3", "condition": "new", "warranty": None, "sale_terms": [], "sold_quantity": None},
        ],
        "currencies": [{"id": "USD", "description": "Dólar", "symbol": "US$", "decimal_places": 2}],
        "conversions": {"USD": 1.0},
    }

    old_tables = MeliTransformer(job_run=old_run, data_source="MOCK").transform_all(raw_old)
    new_tables = MeliTransformer(job_run=new_run, data_source="MOCK").transform_all(raw_new)

    combined = {
        name: pd.concat([old_tables[name], new_tables[name]], ignore_index=True)
        for name in new_tables
    }

    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE MACRO safe_divide(a, b) AS "
        "CASE WHEN b = 0 OR b IS NULL THEN NULL ELSE CAST(a AS DOUBLE) / CAST(b AS DOUBLE) END;"
    )
    for table_name, df in combined.items():
        con.register(table_name, df)

    # Q1: apenas SELLER_A tem 2 anúncios na execução atual (OLD_SELLER fica de fora)
    q1 = con.execute(_adapt_bq_to_duckdb(queries[0])).fetchdf()
    assert len(q1) == 1
    assert q1.iloc[0]["seller_nickname"] == "SELLER_A"
    assert int(q1.iloc[0]["total_listings"]) == 2

    # Q2: apenas 1 seller tem sold_quantity não nulo (10 unidades)
    q2 = con.execute(_adapt_bq_to_duckdb(queries[1])).fetchdf()
    assert int(q2.iloc[0]["sellers_with_reported_sales"]) == 1
    assert float(q2.iloc[0]["avg_sales_per_seller"]) == 10.0

    # Q3: preço ausente (MLA3) não contamina a média -> (900 + 1000) / 2 = 950.0
    q3 = con.execute(_adapt_bq_to_duckdb(queries[2])).fetchdf()
    assert int(q3.iloc[0]["total_items_with_price"]) == 2
    assert float(q3.iloc[0]["avg_price_usd"]) == 950.0
    assert float(q3.iloc[0]["median_price_usd"]) == 950.0

    # Q4: tri-state (1 True, 1 False, 1 NULL -> 50% entre conhecidos, 33.33% no total)
    q4 = con.execute(_adapt_bq_to_duckdb(queries[3])).fetchdf()
    assert int(q4.iloc[0]["items_with_warranty"]) == 1
    assert int(q4.iloc[0]["items_without_warranty"]) == 1
    assert int(q4.iloc[0]["items_unknown_warranty"]) == 1
    assert float(q4.iloc[0]["pct_with_warranty_known"]) == 50.0

    # Q5: 2 perfis de envio na execução atual (soma = 3 itens)
    q5 = con.execute(_adapt_bq_to_duckdb(queries[4])).fetchdf()
    assert int(q5["total_listings"].sum()) == 3