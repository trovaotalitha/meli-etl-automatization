from datetime import datetime
from unittest.mock import patch

import pandas as pd
import pytest

from main import parse_args, run_pipeline
from src.utils.mock_data import generate_mock_raw_data


def _valid_tables(job_run: datetime):
    return {
        "dim_currencies": pd.DataFrame([{"currency_id": "ARS", "JOB_RUN": job_run}]),
        "dim_items": pd.DataFrame([{"item_id": "MLA1", "JOB_RUN": job_run}]),
        "dim_sellers": pd.DataFrame([{"seller_id": 101, "JOB_RUN": job_run}]),
        "dim_shipping": pd.DataFrame([{"shipping_id": "h1", "JOB_RUN": job_run}]),
        "fact_listings": pd.DataFrame(
            [{"item_id": "MLA1", "data_source": "MELI_API", "is_active": True, "JOB_RUN": job_run}]
        ),
    }


def test_parse_args_defaults_and_flags():
    default_args = parse_args([])
    assert default_args.mock is False
    assert default_args.dry_run is False
    assert default_args.output_dir == "output/dry_run"

    custom_args = parse_args(["--mock", "--dry-run", "--output-dir", "tmp/out", "--config", "cfg.yaml"])
    assert custom_args.mock is True
    assert custom_args.dry_run is True
    assert custom_args.output_dir == "tmp/out"
    assert custom_args.config == "cfg.yaml"


def test_run_pipeline_api_orchestration(sample_config, job_run, monkeypatch):
    monkeypatch.delenv("USE_MOCK_DATA", raising=False)
    tables = _valid_tables(job_run)

    with (
        patch("main.load_dotenv") as mock_dotenv,
        patch("main.load_config", return_value=sample_config) as mock_cfg,
        patch("main.MeliExtractor") as mock_ext_cls,
        patch("main.MeliTransformer") as mock_trf_cls,
        patch("main.BigQueryLoader") as mock_load_cls,
    ):
        mock_ext_cls.return_value.extract_all.return_value = {"raw": True}
        mock_trf_cls.return_value.transform_all.return_value = tables

        result = run_pipeline(use_mock=False, dry_run=False)

        mock_dotenv.assert_called_once()
        mock_cfg.assert_called_once()
        mock_ext_cls.assert_called_once_with(sample_config)

        _, kwargs = mock_trf_cls.call_args
        assert isinstance(kwargs["job_run"], datetime)
        assert kwargs["job_run"].tzinfo is None
        assert kwargs["data_source"] == "MELI_API"

        mock_load_cls.assert_called_once_with(sample_config)
        mock_load_cls.return_value.load_all.assert_called_once_with(tables)
        assert result is tables


def test_run_pipeline_mock_and_dry_run_end_to_end(sample_config, tmp_path, monkeypatch):
    monkeypatch.delenv("USE_MOCK_DATA", raising=False)
    sample_config["extraction"]["max_records"] = 25

    with (
        patch("main.load_dotenv"),
        patch("main.load_config", return_value=sample_config),
        patch("main.BigQueryLoader") as mock_load_cls,
    ):
        tables = run_pipeline(use_mock=True, dry_run=True, output_dir=str(tmp_path))

    mock_load_cls.assert_not_called()
    assert len(tables["fact_listings"]) == 25
    assert (tables["fact_listings"]["data_source"] == "MOCK").all()
    assert (tmp_path / "fact_listings.parquet").exists()
    assert (tmp_path / "dim_sellers.parquet").exists()


def test_run_pipeline_raises_on_empty_fact_listings(sample_config, monkeypatch):
    monkeypatch.delenv("USE_MOCK_DATA", raising=False)

    with (
        patch("main.load_dotenv"),
        patch("main.load_config", return_value=sample_config),
        patch("main.MeliExtractor") as mock_ext_cls,
        patch("main.MeliTransformer") as mock_trf_cls,
        patch("main.BigQueryLoader") as mock_load_cls,
    ):
        mock_ext_cls.return_value.extract_all.return_value = {}
        mock_trf_cls.return_value.transform_all.return_value = {"fact_listings": pd.DataFrame()}

        with pytest.raises(RuntimeError, match="fact_listings"):
            run_pipeline(use_mock=False, dry_run=False)

        mock_load_cls.assert_not_called()


def test_generate_mock_raw_data_contract_and_edge_cases():
    payload = generate_mock_raw_data(total_items=120, seed=42)

    assert len(payload["search_results"]) == 120
    assert len(payload["items_details"]) == 120

    sample_detail = payload["items_details"][0]
    for required_key in (
        "id",
        "title",
        "price",
        "currency_id",
        "condition",
        "permalink",
        "seller_id",
        "shipping",
        "warranty",
        "sale_terms",
        "sold_quantity",
        "available_quantity",
    ):
        assert required_key in sample_detail

    assert any(item["sold_quantity"] is None for item in payload["items_details"])
    assert any(item["warranty"] == "Sin garantía" for item in payload["items_details"])
    assert any(
        item["warranty"] is None and not item["sale_terms"]
        for item in payload["items_details"]
    )