import argparse
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Sequence

import pandas as pd
from dotenv import load_dotenv

from src.services.extract import MeliExtractor
from src.services.load import BigQueryLoader
from src.services.transform import MeliTransformer
from src.utils.config_loader import load_config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("meli_etl")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pipeline ETL automatizado Mercado Livre (MLA) -> BigQuery."
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Executa o pipeline com massa sintética (src/utils/mock_data.py) sem chamar a API.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa Extract + Transform e salva as tabelas localmente em Parquet, sem enviar ao BigQuery.",
    )
    parser.add_argument(
        "--output-dir",
        default="output/dry_run",
        help="Diretório de saída local usado em conjunto com --dry-run (padrão: output/dry_run).",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Caminho alternativo para o arquivo config.yaml.",
    )
    return parser.parse_args(argv)


def _load_mock_raw_data(total_items: int) -> Dict[str, object]:
    """Importa o gerador de mock sob demanda para mantê-lo fora da imagem de produção."""
    try:
        from src.utils.mock_data import generate_mock_raw_data
    except ImportError as exc:
        raise RuntimeError(
            "Modo --mock indisponível neste ambiente: módulo 'src.utils.mock_data' não encontrado."
        ) from exc
    return generate_mock_raw_data(total_items=total_items)


def export_dry_run(tables: Dict[str, pd.DataFrame], output_dir: str) -> Path:
    """Exporta os DataFrames do Star Schema para arquivos Parquet locais."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)

    for table_name, df in tables.items():
        file_path = destination / f"{table_name}.parquet"
        df.to_parquet(file_path, index=False)
        logger.info("Dry-run: '%s' (%d linhas) salva em %s", table_name, len(df), file_path)

    return destination


def run_pipeline(
    use_mock: bool = False,
    dry_run: bool = False,
    output_dir: str = "output/dry_run",
    config_path: Optional[str] = None,
) -> Dict[str, pd.DataFrame]:
    """Orquestra as etapas Extract, Transform e Load (ou exportação local em dry-run)."""
    load_dotenv()
    config = load_config(config_path) if config_path else load_config()

    # Flag de CLI tem precedência; fallback de ambiente mantido apenas para compatibilidade
    env_mock = os.getenv("USE_MOCK_DATA", "false").strip().lower() == "true"
    is_mock_mode = use_mock or env_mock
    data_source = "MOCK" if is_mock_mode else "MELI_API"

    job_run = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    logger.info(
        "=== Iniciando Pipeline ETL Mercado Livre | JOB_RUN: %s | SOURCE: %s | DRY_RUN: %s ===",
        job_run,
        data_source,
        dry_run,
    )

    # 1. Extract
    if is_mock_mode:
        if env_mock and not use_mock:
            logger.warning(
                "USE_MOCK_DATA=true detectado no ambiente. Prefira passar a flag --mock na CLI."
            )
        max_records = config["extraction"].get("max_records", 250)
        logger.warning("Modo MOCK ativo: gerando %d registros sintéticos.", max_records)
        raw_data = _load_mock_raw_data(total_items=max_records)
    else:  # Para uso com o access_token da https://api.mercadolibre.com/sites/MLA/
        extractor = MeliExtractor(config)
        raw_data = extractor.extract_all()

    # 2. Transform
    exclude_keywords = config["extraction"].get("exclude_keywords", [])
    transformer = MeliTransformer(
        job_run=job_run,
        data_source=data_source,
        exclude_keywords=exclude_keywords,
    )
    star_schema_tables = transformer.transform_all(raw_data)

    fact_df = star_schema_tables.get("fact_listings")
    if fact_df is None or fact_df.empty:
        raise RuntimeError(
            "Pipeline abortado: nenhum registro válido encontrado em 'fact_listings'."
        )

    # 3. Load ou Dry-Run local
    if dry_run:
        export_dry_run(star_schema_tables, output_dir=output_dir)
    else:
        loader = BigQueryLoader(config)
        loader.load_all(star_schema_tables)

    logger.info(
        "=== Pipeline ETL finalizado com sucesso | JOB_RUN: %s | SOURCE: %s ===",
        job_run,
        data_source,
    )
    return star_schema_tables


if __name__ == "__main__":
    cli_args = parse_args()
    run_pipeline(
        use_mock=cli_args.mock,
        dry_run=cli_args.dry_run,
        output_dir=cli_args.output_dir,
        config_path=cli_args.config,
    )