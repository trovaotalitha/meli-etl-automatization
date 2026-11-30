import logging
import os
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from google.cloud import bigquery

from src.schemas.bq_schemas import TABLE_CONFIGS

logger = logging.getLogger(__name__)

VALID_DATA_SOURCES = {"MOCK", "MELI_API"}
LOAD_ORDER = (
    "dim_currencies",
    "dim_items",
    "dim_sellers",
    "dim_shipping",
    "fact_listings",
)


class BigQueryLoader:
    """Carrega DataFrames do Star Schema no BigQuery com staging, transação atômica e MERGE."""

    def __init__(self, config: Dict[str, Any]) -> None:
        self.project_id = os.getenv("GCP_PROJECT_ID")
        if not self.project_id:
            raise EnvironmentError("Variável de ambiente GCP_PROJECT_ID não definida.")

        bq_cfg = config["bigquery"]
        self.dataset_id = bq_cfg["dataset_id"]
        self.staging_suffix = bq_cfg.get("staging_suffix", "_stg")
        self.location = bq_cfg.get("location", "US")
        self.client = bigquery.Client(project=self.project_id)

    def _ensure_dataset(self) -> None:
        """Garante que o dataset exista na região configurada (chamado uma única vez)."""
        dataset_ref = bigquery.Dataset(f"{self.project_id}.{self.dataset_id}")
        dataset_ref.location = self.location
        dataset_ref.description = "Dataset do pipeline ETL Mercado Livre Argentina (MLA)"
        self.client.create_dataset(dataset_ref, exists_ok=True)

    def _ensure_table(
        self,
        table_name: str,
        schema: List[bigquery.SchemaField],
        description: Optional[str] = None,
    ) -> str:
        """Garante que a tabela final exista com schema e descrição alinhados ao DDL."""
        table_id = f"{self.project_id}.{self.dataset_id}.{table_name}"
        table = bigquery.Table(table_id, schema=schema)
        if description:
            table.description = description
        self.client.create_table(table, exists_ok=True)
        return table_id

    def _load_to_staging(
        self,
        df: pd.DataFrame,
        staging_table_id: str,
        schema: List[bigquery.SchemaField],
    ) -> None:
        """Carrega o DataFrame na tabela temporária de staging sobrescrevendo execuções anteriores."""
        job_config = bigquery.LoadJobConfig(
            schema=schema,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        load_job = self.client.load_table_from_dataframe(
            df,
            staging_table_id,
            job_config=job_config,
            location=self.location,
        )
        load_job.result()

    @staticmethod
    def _extract_data_sources(df: pd.DataFrame) -> List[str]:
        """Extrai e valida os valores de data_source presentes na tabela fato."""
        if "data_source" not in df.columns:
            return []

        sources = sorted(
            {str(val).strip().upper() for val in df["data_source"].dropna().unique()}
        )
        invalid = [src for src in sources if src not in VALID_DATA_SOURCES]
        if invalid:
            raise ValueError(
                f"Valores inválidos em data_source: {invalid}. "
                f"Permitidos: {sorted(VALID_DATA_SOURCES)}."
            )
        return sources

    def _build_merge_sql(
        self,
        table_name: str,
        target_table_id: str,
        staging_table_id: str,
        pk_column: str,
        schema: List[bigquery.SchemaField],
        data_sources: Optional[List[str]] = None,
    ) -> str:
        """Monta o SQL de MERGE (Upsert), inativando anúncios ausentes na fact_listings."""
        all_cols = [field.name for field in schema]
        update_cols = [col for col in all_cols if col != pk_column]

        update_clause = ", ".join(f"T.{col} = S.{col}" for col in update_cols)
        insert_cols = ", ".join(all_cols)
        insert_vals = ", ".join(f"S.{col}" for col in all_cols)

        not_matched_by_source = ""
        if table_name == "fact_listings" and data_sources:
            formatted_sources = ", ".join(f"'{src}'" for src in data_sources)
            not_matched_by_source = (
                f"\nWHEN NOT MATCHED BY SOURCE "
                f"AND T.data_source IN ({formatted_sources}) "
                f"AND T.is_active = TRUE THEN\n"
                f"  UPDATE SET T.is_active = FALSE"
            )

        return (
            f"MERGE `{target_table_id}` AS T\n"
            f"USING `{staging_table_id}` AS S\n"
            f"ON T.{pk_column} = S.{pk_column}\n"
            f"WHEN MATCHED THEN\n"
            f"  UPDATE SET {update_clause}\n"
            f"WHEN NOT MATCHED THEN\n"
            f"  INSERT ({insert_cols})\n"
            f"  VALUES ({insert_vals})"
            f"{not_matched_by_source};"
        )

    def _execute_atomic_merges(self, merge_statements: List[str]) -> None:
        """Executa todos os MERGEs dentro de uma única transação BigQuery."""
        transaction_sql = (
            "BEGIN TRANSACTION;\n\n"
            + "\n\n".join(merge_statements)
            + "\n\nCOMMIT TRANSACTION;"
        )
        query_job = self.client.query(transaction_sql, location=self.location)
        query_job.result()

    def _cleanup_staging_tables(self, staging_table_ids: List[str]) -> None:
        """Remove as tabelas temporárias de staging após a conclusão da carga."""
        for staging_table_id in staging_table_ids:
            try:
                self.client.delete_table(staging_table_id, not_found_ok=True)
                logger.info("Tabela de staging removida: %s", staging_table_id)
            except Exception as exc:
                logger.warning(
                    "Falha ao remover tabela de staging '%s': %s",
                    staging_table_id,
                    exc,
                )

    def load_all(self, tables: Dict[str, pd.DataFrame]) -> None:
        """Carrega todas as tabelas em 2 fases: staging completa -> transação MERGE -> limpeza."""
        fact_df = tables.get("fact_listings")
        if fact_df is None or fact_df.empty:
            raise ValueError(
                "Carga abortada: 'fact_listings' está vazia. "
                "Nenhum dado foi enviado ao BigQuery."
            )

        self._ensure_dataset()

        staged_items: List[Tuple[str, str, str, Dict[str, Any], pd.DataFrame]] = []
        created_staging_ids: List[str] = []

        try:
            # Fase 1: Garante tabelas finais e carrega TODAS as stagings antes de iniciar MERGEs
            for table_name in LOAD_ORDER:
                df = tables.get(table_name)
                if df is None or df.empty:
                    logger.warning("Tabela '%s' vazia. Pulando carga.", table_name)
                    continue

                cfg = TABLE_CONFIGS[table_name]
                schema = cfg["schema"]
                target_table_id = self._ensure_table(
                    table_name=table_name,
                    schema=schema,
                    description=cfg.get("description"),
                )
                staging_table_id = (
                    f"{self.project_id}.{self.dataset_id}.{table_name}{self.staging_suffix}"
                )

                logger.info(
                    "Carregando %d registros em staging '%s'...",
                    len(df),
                    staging_table_id,
                )
                self._load_to_staging(df, staging_table_id, schema)
                created_staging_ids.append(staging_table_id)
                staged_items.append(
                    (table_name, target_table_id, staging_table_id, cfg, df)
                )

            # Fase 2: Monta e executa todos os MERGEs em uma única transação atômica
            merge_statements: List[str] = []
            for table_name, target_table_id, staging_table_id, cfg, df in staged_items:
                data_sources = (
                    self._extract_data_sources(df)
                    if table_name == "fact_listings"
                    else None
                )
                merge_statements.append(
                    self._build_merge_sql(
                        table_name=table_name,
                        target_table_id=target_table_id,
                        staging_table_id=staging_table_id,
                        pk_column=cfg["pk"],
                        schema=cfg["schema"],
                        data_sources=data_sources,
                    )
                )

            logger.info(
                "Executando transação atômica de MERGE para %d tabelas...",
                len(merge_statements),
            )
            self._execute_atomic_merges(merge_statements)
            logger.info("Carga atômica concluída com sucesso no BigQuery.")
        finally:
            if created_staging_ids:
                self._cleanup_staging_tables(created_staging_ids)