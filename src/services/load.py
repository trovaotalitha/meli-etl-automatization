import logging
import os
from typing import Any, Dict, List

import pandas as pd
from google.cloud import bigquery

from src.schemas.bq_schemas import TABLE_CONFIGS

logger = logging.getLogger(__name__)


class BigQueryLoader:
    """Carrega DataFrames do Star Schema no BigQuery com idempotência via MERGE."""

    def __init__(self, config: Dict[str, Any]) -> None:
        self.project_id = os.getenv("GCP_PROJECT_ID")
        if not self.project_id:
            raise EnvironmentError("Variável de ambiente GCP_PROJECT_ID não definida.")

        self.dataset_id = config["bigquery"]["dataset_id"]
        self.staging_suffix = config["bigquery"].get("staging_suffix", "_stg")
        self.client = bigquery.Client(project=self.project_id)

    def _ensure_dataset_and_table(
        self, table_name: str, schema: List[bigquery.SchemaField]
    ) -> None:
        dataset_ref = bigquery.Dataset(f"{self.project_id}.{self.dataset_id}")
        self.client.create_dataset(dataset_ref, exists_ok=True)

        table_id = f"{self.project_id}.{self.dataset_id}.{table_name}"
        table = bigquery.Table(table_id, schema=schema)
        self.client.create_table(table, exists_ok=True)

    def _load_to_staging(
        self,
        df: pd.DataFrame,
        staging_table_id: str,
        schema: List[bigquery.SchemaField],
    ) -> None:
        job_config = bigquery.LoadJobConfig(
            schema=schema,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        load_job = self.client.load_table_from_dataframe(
            df, staging_table_id, job_config=job_config
        )
        load_job.result()

    def _merge_from_staging(
        self,
        target_table_id: str,
        staging_table_id: str,
        pk_column: str,
        schema: List[bigquery.SchemaField],
    ) -> None:
        all_cols = [field.name for field in schema]
        update_cols = [col for col in all_cols if col != pk_column]

        update_clause = ", ".join([f"T.{col} = S.{col}" for col in update_cols])
        insert_cols = ", ".join(all_cols)
        insert_vals = ", ".join([f"S.{col}" for col in all_cols])

        merge_sql = f"""
        MERGE `{target_table_id}` AS T
        USING `{staging_table_id}` AS S
        ON T.{pk_column} = S.{pk_column}
        WHEN MATCHED THEN
          UPDATE SET {update_clause}
        WHEN NOT MATCHED THEN
          INSERT ({insert_cols})
          VALUES ({insert_vals})
        """
        query_job = self.client.query(merge_sql)
        query_job.result()

    def load_all(self, tables: Dict[str, pd.DataFrame]) -> None:
        load_order = [
            "dim_currencies",
            "dim_items",
            "dim_sellers",
            "dim_shipping",
            "fact_listings",
        ]

        for table_name in load_order:
            df = tables.get(table_name)
            if df is None or df.empty:
                logger.warning("Tabela '%s' vazia. Pulando carga.", table_name)
                continue

            cfg = TABLE_CONFIGS[table_name]
            schema = cfg["schema"]
            pk = cfg["pk"]

            target_table_id = f"{self.project_id}.{self.dataset_id}.{table_name}"
            staging_table_id = (
                f"{self.project_id}.{self.dataset_id}.{table_name}{self.staging_suffix}"
            )

            logger.info("Carregando %d registros em '%s'...", len(df), table_name)
            self._ensure_dataset_and_table(table_name, schema)
            self._load_to_staging(df, staging_table_id, schema)
            self._merge_from_staging(target_table_id, staging_table_id, pk, schema)
            logger.info("MERGE concluído com sucesso para '%s'.", table_name)