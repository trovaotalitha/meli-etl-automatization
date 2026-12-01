from datetime import datetime

import pandas as pd

from scripts.report import (
    compute_business_metrics,
    fetch_listings_from_parquet,
    format_markdown_report,
    generate_dashboard_image,
)
from src.services.transform import MeliTransformer
from src.utils.mock_data import generate_mock_raw_data


def test_report_end_to_end_from_parquet(tmp_path):
    raw = generate_mock_raw_data(total_items=40, seed=42)
    tables = MeliTransformer(job_run=datetime(2026, 11, 30, 12, 0, 0), data_source="MOCK").transform_all(raw)

    parquet_dir = tmp_path / "dry_run"
    parquet_dir.mkdir()
    for name, df in tables.items():
        df.to_parquet(parquet_dir / f"{name}.parquet", index=False)

    merged = fetch_listings_from_parquet(str(parquet_dir), data_source="MOCK")
    metrics = compute_business_metrics(merged)

    assert metrics["meta"]["total_items"] == 40
    assert metrics["meta"]["data_sources"] == ["MOCK"]
    assert "median_price_usd" in metrics["q3_prices"].columns
    assert set(metrics["q4_warranty"]["Status Garantia"]) == {
        "Com Garantia",
        "Sem Garantia (explícito)",
        "Não Informado (NULL)",
    }

    md = format_markdown_report(metrics)
    assert "DADOS SIMULADOS" in md.upper() or "MODO SIMULADO" in md.upper()

    img_file = generate_dashboard_image(merged, metrics, output_path=str(tmp_path / "panel.png"))
    assert img_file.exists()
    assert img_file.stat().st_size > 0


def test_report_handles_empty_dataframe_without_crashing(tmp_path):
    empty_df = pd.DataFrame(
        columns=[
            "item_id",
            "seller_id",
            "seller_nickname",
            "price_usd",
            "sold_quantity",
            "has_warranty",
            "mode",
            "logistic_type",
            "free_shipping",
            "store_pick_up",
            "data_source",
            "JOB_RUN",
        ]
    )
    metrics = compute_business_metrics(empty_df)
    img_file = generate_dashboard_image(empty_df, metrics, output_path=str(tmp_path / "empty.png"))

    assert metrics["meta"]["total_items"] == 0
    assert img_file.exists()