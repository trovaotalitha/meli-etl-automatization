from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.services.load import BigQueryLoader


def test_loader_raises_without_project_id(sample_config, monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    with pytest.raises(EnvironmentError, match="GCP_PROJECT_ID"):
        BigQueryLoader(sample_config)


def test_loader_load_all_executes_staging_and_merge(
    sample_config, sample_raw_data, job_run, monkeypatch, caplog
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
            "dim_items": pd.DataFrame(),  # Deve ser pulada com warning
            "dim_sellers": None,          # Deve ser pulada com warning
            "dim_shipping": pd.DataFrame(),
            "fact_listings": pd.DataFrame(),
        }

        loader.load_all(tables)

        assert mock_client.create_dataset.call_count == 1
        assert mock_client.create_table.call_count == 1
        assert mock_client.load_table_from_dataframe.call_count == 1
        assert mock_client.query.call_count == 1

        merge_sql = mock_client.query.call_args[0][0]
        assert "MERGE `test-gcp-project.meli_etl_test.dim_currencies` AS T" in merge_sql
        assert "USING `test-gcp-project.meli_etl_test.dim_currencies_stg` AS S" in merge_sql
        assert "ON T.currency_id = S.currency_id" in merge_sql
        assert "Tabela 'dim_items' vazia. Pulando carga." in caplog.text