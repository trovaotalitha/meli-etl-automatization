import pandas as pd
import pytest
import logging

from src.services.transform import MeliTransformer


def test_transform_all_star_schema(sample_raw_data, job_run):
    transformer = MeliTransformer(job_run=job_run)
    tables = transformer.transform_all(sample_raw_data)

    assert set(tables.keys()) == {
        "dim_currencies",
        "dim_items",
        "dim_sellers",
        "dim_shipping",
        "fact_listings",
    }

    fact = tables["fact_listings"]
    assert len(fact) == 2
    assert (fact["JOB_RUN"] == job_run).all()

    row_1 = fact[fact["item_id"] == "MLA1"].iloc[0]
    assert row_1["price_usd"] == 1000.0
    assert row_1["sold_quantity"] == 7
    assert bool(row_1["has_warranty"]) is True

    row_2 = fact[fact["item_id"] == "MLA2"].iloc[0]
    assert row_2["price_usd"] == 1200.0
    assert pd.isna(row_2["sold_quantity"])
    assert bool(row_2["has_warranty"]) is False

    # Mesmo vendedor nas duas publicações -> 1 registro único em dim_sellers
    assert len(tables["dim_sellers"]) == 1


def test_transform_all_filters_used_invalid_and_duplicates(sample_raw_data, job_run, caplog):
    sample_raw_data["search_results"].extend(
        [
            {"title": "Sem ID"},
            {"id": "MLA_USED", "condition": "used", "currency_id": "ARS", "price": 500},
            sample_raw_data["search_results"][0].copy(),
        ]
    )

    transformer = MeliTransformer(job_run=job_run)
    with caplog.at_level(logging.INFO):
        tables = transformer.transform_all(sample_raw_data)

    assert len(tables["fact_listings"]) == 2
    assert "MLA_USED" not in set(tables["fact_listings"]["item_id"])
    assert "Removidos 1 registros duplicados" in caplog.text


def test_transform_all_empty_results(job_run):
    transformer = MeliTransformer(job_run=job_run)
    tables = transformer.transform_all(
        {"search_results": [], "items_details": [], "currencies": [], "conversions": {}}
    )

    assert tables["fact_listings"].empty
    assert tables["dim_currencies"].empty
    assert list(tables["dim_currencies"].columns) == [
        "currency_id",
        "description",
        "symbol",
        "decimal_places",
        "JOB_RUN",
    ]


def test_validate_integrity_raises_on_missing_fk(job_run):
    transformer = MeliTransformer(job_run=job_run)
    broken_tables = {
        "dim_items": pd.DataFrame([{"item_id": "MLA1"}]),
        "dim_sellers": pd.DataFrame([{"seller_id": 101}]),
        "dim_shipping": pd.DataFrame([{"shipping_id": "hash1"}]),
        "dim_currencies": pd.DataFrame([{"currency_id": "ARS"}]),
        "fact_listings": pd.DataFrame(
            [
                {
                    "item_id": "MLA1",
                    "seller_id": 999,  # FK inexistente em dim_sellers
                    "shipping_id": "hash1",
                    "currency_id": "ARS",
                }
            ]
        ),
    }

    with pytest.raises(ValueError, match="Erro de integridade referencial"):
        transformer._validate_integrity(broken_tables)


def test_validate_integrity_empty_fact_logs_warning(job_run, caplog):
    transformer = MeliTransformer(job_run=job_run)
    transformer._validate_integrity({"fact_listings": pd.DataFrame()})
    assert "fact_listings está vazia" in caplog.text