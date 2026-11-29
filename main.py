import logging
from datetime import datetime, timezone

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


def run_pipeline() -> None:
    load_dotenv()
    config = load_config()

    job_run = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    logger.info("=== Iniciando Pipeline ETL Mercado Livre | JOB_RUN: %s ===", job_run)

    extractor = MeliExtractor(config)
    raw_data = extractor.extract_all()

    transformer = MeliTransformer(job_run=job_run)
    star_schema_tables = transformer.transform_all(raw_data)

    loader = BigQueryLoader(config)
    loader.load_all(star_schema_tables)

    logger.info("=== Pipeline ETL finalizado com sucesso | JOB_RUN: %s ===", job_run)


if __name__ == "__main__":
    run_pipeline()