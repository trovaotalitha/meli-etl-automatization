from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.services.load import BigQueryLoader


def test_loader_raises_without_project_id(sample_config, monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    with pytest.raises(EnvironmentError, match="GCP_PROJECT_ID"):
        BigQueryLoader(sample_config)


def test_loader_raises_on_empty_fact_listings(sample_config, monkeypatch):
    monkeypatch.setenv("GCP_PROJECT_ID", "test-gcp-project")
    with patch("src.services.load.bigquery.Client"):
        loader = BigQueryLoader(sample_config)
        with pytest.raises(ValueError, match="fact_listings"):
            loader.load_all({"fact_listings": pd.DataFrame()})


def test_loader_raises_on_invalid_data_source(sample_config, job_run, monkeypatch):
    monkeypatch.setenv("GCP_PROJECT_ID", "test-gcp-project")
    with patch("src.services.load.bigquery.Client") as mock_bq_client_cls:
        mock_client = MagicMock()
        mock_bq_client_cls.return_value = mock_client

        loader = BigQueryLoader(sample_config)
        tables = {
            "fact_listings": pd.DataFrame(
                [
                    {
                        "item_id": "MLA1",
                        "seller_id": 101,
                        "shipping_id": "hash1",
                        "currency_id": "ARS",
                        "price_local": 1000.0,
                        "price_usd": 1.0,
                        "exchange_rate": 0.001,
                        "sold_quantity": 5,
                        "available_quantity": 10,
                        "has_warranty": True,
                        "data_source": "INVALID_SOURCE",
                        "is_active": True,
                        "JOB_RUN": job_run,
                    }
                ]
            )
        }

        with pytest.raises(ValueError, match="Valores inválidos em data_source"):
            loader.load_all(tables)

        # Garante que a tabela de staging criada na Fase 1 foi limpa no finally
        assert mock_client.delete_table.call_count == 1


def test_loader_load_all_executes_atomic_staging_merge_and_cleanup(
    sample_config, job_run, monkeypatch, caplog
):
    monkeypatch.setenv("GCP_PROJECT_ID", "test-gcp-project")

    with patch("src.services.load.bigquery.Client") as mock_bq_client_cls:
        mock_client = MagicMock()
        mock_bq_client_cls.return_value = mock_client

        loader = BigQueryLoader(sample_config)
        tables = {
            "dim_currencies": pd.DataFrame(
                [
                    {
                        "currency_id": "ARS",
                        "description": "Peso",
                        "symbol": "$",
                        "decimal_places": 2,
                        "JOB_RUN": job_run,
                    }
                ]
            ),
            "dim_items": pd.DataFrame(),
            "dim_sellers": None,
            "dim_shipping": pd.DataFrame(),
            "fact_listings": pd.DataFrame(
                [
                    {
                        "item_id": "MLA1",
                        "seller_id": 101,
                        "shipping_id": "hash1",
                        "currency_id": "ARS",
                        "price_local": 1000.0,
                        "price_usd": 1.0,
                        "exchange_rate": 0.001,
                        "sold_quantity": 5,
                        "available_quantity": 10,
                        "has_warranty": True,
                        "data_source": "MOCK",
                        "is_active": True,
                        "JOB_RUN": job_run,
                    }
                ]
            ),
        }

        loader.load_all(tables)

        assert mock_client.create_dataset.call_count == 1
        assert mock_client.create_table.call_count == 2
        assert mock_client.load_table_from_dataframe.call_count == 2
        assert mock_client.query.call_count == 1
        assert mock_client.delete_table.call_count == 2

        tx_sql = mock_client.query.call_args[0][0]
        assert "BEGIN TRANSACTION;" in tx_sql
        assert "MERGE `test-gcp-project.meli_etl_test.dim_currencies` AS T" in tx_sql
        assert "MERGE `test-gcp-project.meli_etl_test.fact_listings` AS T" in tx_sql
        assert "WHEN NOT MATCHED BY SOURCE AND T.data_source IN ('MOCK')" in tx_sql
        assert "UPDATE SET T.is_active = FALSE" in tx_sql
        assert "COMMIT TRANSACTION;" in tx_sql
        assert "Tabela 'dim_items' vazia. Pulando carga." in caplog.text