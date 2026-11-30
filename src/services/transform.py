import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd

from src.utils.transform_helpers import extract_warranty, generate_shipping_id

logger = logging.getLogger(__name__)


class MeliTransformer:
    """Transforma payloads brutos do Mercado Livre no modelo Star Schema em Pandas."""

    def __init__(
        self,
        job_run: datetime,
        data_source: str = "MELI_API",
        exclude_keywords: Optional[List[str]] = None,
    ) -> None:
        self.job_run = job_run
        self.data_source = data_source
        self.exclude_keywords = [
            kw.strip().lower() for kw in (exclude_keywords or []) if kw and kw.strip()
        ]

    @staticmethod
    def _to_positive_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        return numeric if numeric > 0 else None

    @staticmethod
    def _to_non_negative_int(value: Any) -> Optional[int]:
        if value is None:
            return None
        try:
            numeric = int(value)
        except (TypeError, ValueError):
            return None
        return numeric if numeric >= 0 else None

    def _is_irrelevant_title(self, title: Optional[str]) -> bool:
        if not title or not self.exclude_keywords:
            return False
        normalized_title = str(title).lower()
        return any(keyword in normalized_title for keyword in self.exclude_keywords)

    def _build_dim_currencies(self, currencies: List[Dict[str, Any]]) -> pd.DataFrame:
        df = pd.DataFrame(currencies)
        if df.empty:
            return pd.DataFrame(
                columns=["currency_id", "description", "symbol", "decimal_places", "JOB_RUN"]
            )

        df = df.rename(columns={"id": "currency_id"})
        df = df[["currency_id", "description", "symbol", "decimal_places"]].copy()
        df = df.drop_duplicates(subset=["currency_id"], keep="last")
        df["decimal_places"] = (
            pd.to_numeric(df["decimal_places"], errors="coerce").fillna(2).astype("Int64")
        )
        df["JOB_RUN"] = self.job_run
        return df

    def _validate_integrity(self, tables: Dict[str, pd.DataFrame]) -> None:
        fact = tables["fact_listings"]
        if fact.empty:
            logger.warning("fact_listings está vazia. Nenhuma integridade referencial para validar.")
            return

        checks = [
            ("item_id", "dim_items", "item_id"),
            ("seller_id", "dim_sellers", "seller_id"),
            ("shipping_id", "dim_shipping", "shipping_id"),
            ("currency_id", "dim_currencies", "currency_id"),
        ]

        for fk_col, dim_name, pk_col in checks:
            dim_keys = set(tables[dim_name][pk_col].dropna())
            fact_keys = set(fact[fk_col].dropna())
            missing = fact_keys - dim_keys
            if missing:
                raise ValueError(
                    f"Erro de integridade referencial: {len(missing)} chaves de '{fk_col}' "
                    f"em fact_listings não existem em {dim_name}.{pk_col}."
                )

        logger.info("Validação de integridade referencial concluída com sucesso.")

    def transform_all(self, raw_data: Dict[str, Any]) -> Dict[str, pd.DataFrame]:
        search_results = raw_data.get("search_results", [])
        items_details = raw_data.get("items_details", [])
        currencies = raw_data.get("currencies", [])
        conversions = raw_data.get("conversions", {})

        details_map = {item["id"]: item for item in items_details if "id" in item}

        records: List[Dict[str, Any]] = []
        filtered_irrelevant = 0

        for res in search_results:
            item_id = res.get("id")
            if not item_id:
                continue

            detail = details_map.get(item_id, {})
            condition = detail.get("condition") or res.get("condition")
            if condition != "new":
                continue

            title = detail.get("title") or res.get("title")
            if self._is_irrelevant_title(title):
                filtered_irrelevant += 1
                continue

            seller = res.get("seller") or {}
            raw_seller_id = seller.get("id")
            if raw_seller_id is None:
                raw_seller_id = detail.get("seller_id")
            seller_id = self._to_non_negative_int(raw_seller_id)
            seller_nickname = seller.get("nickname")
            power_seller_status = (
                (seller.get("seller_reputation") or {}).get("power_seller_status")
            )

            shipping = detail.get("shipping") or res.get("shipping") or {}
            mode = str(shipping.get("mode") or "not_specified")
            logistic_type = str(shipping.get("logistic_type") or "not_specified")
            free_shipping = bool(shipping.get("free_shipping", False))
            store_pick_up = bool(
                shipping.get("store_pick_up") or shipping.get("local_pick_up") or False
            )
            shipping_id = generate_shipping_id(
                mode, logistic_type, free_shipping, store_pick_up
            )

            currency_id = detail.get("currency_id") or res.get("currency_id")

            raw_price = detail.get("price")
            if raw_price is None:
                raw_price = res.get("price")
            price_local = self._to_positive_float(raw_price)

            raw_rate = conversions.get(currency_id) if currency_id is not None else None
            exchange_rate = self._to_positive_float(raw_rate)

            price_usd = (
                round(price_local * exchange_rate, 2)
                if price_local is not None and exchange_rate is not None
                else None
            )

            raw_sold = detail.get("sold_quantity")
            if raw_sold is None:
                raw_sold = res.get("sold_quantity")
            sold_quantity = self._to_non_negative_int(raw_sold)

            raw_available = detail.get("available_quantity")
            if raw_available is None:
                raw_available = res.get("available_quantity")
            available_quantity = self._to_non_negative_int(raw_available)

            has_warranty, warranty_desc = extract_warranty(detail)

            records.append(
                {
                    "item_id": str(item_id),
                    "title": title,
                    "condition": condition,
                    "warranty_description": warranty_desc,
                    "permalink": detail.get("permalink") or res.get("permalink"),
                    "seller_id": seller_id,
                    "seller_nickname": seller_nickname,
                    "power_seller_status": power_seller_status,
                    "shipping_id": shipping_id,
                    "mode": mode,
                    "logistic_type": logistic_type,
                    "free_shipping": free_shipping,
                    "store_pick_up": store_pick_up,
                    "currency_id": currency_id,
                    "price_local": price_local,
                    "price_usd": price_usd,
                    "exchange_rate": exchange_rate,
                    "sold_quantity": sold_quantity,
                    "available_quantity": available_quantity,
                    "has_warranty": has_warranty,
                }
            )

        if filtered_irrelevant:
            logger.info(
                "Removidos %d anúncios irrelevantes pelo filtro de palavras-chave.",
                filtered_irrelevant,
            )

        base_df = pd.DataFrame(records)

        if base_df.empty:
            logger.warning("Nenhum registro válido encontrado após a filtragem.")
            return {
                "dim_currencies": self._build_dim_currencies(currencies),
                "dim_items": pd.DataFrame(),
                "dim_sellers": pd.DataFrame(),
                "dim_shipping": pd.DataFrame(),
                "fact_listings": pd.DataFrame(),
            }

        initial_count = len(base_df)
        base_df = base_df.drop_duplicates(subset=["item_id"], keep="last").reset_index(drop=True)
        if len(base_df) < initial_count:
            logger.info(
                "Removidos %d registros duplicados na paginação.",
                initial_count - len(base_df),
            )

        dim_currencies = self._build_dim_currencies(currencies)

        dim_items = (
            base_df[["item_id", "title", "condition", "warranty_description", "permalink"]]
            .drop_duplicates(subset=["item_id"], keep="last")
            .copy()
        )
        dim_items["JOB_RUN"] = self.job_run

        dim_sellers = (
            base_df[["seller_id", "seller_nickname", "power_seller_status"]]
            .dropna(subset=["seller_id"])
            .drop_duplicates(subset=["seller_id"], keep="last")
            .copy()
        )
        dim_sellers["seller_id"] = dim_sellers["seller_id"].astype("Int64")
        dim_sellers["JOB_RUN"] = self.job_run

        dim_shipping = (
            base_df[["shipping_id", "mode", "logistic_type", "free_shipping", "store_pick_up"]]
            .drop_duplicates(subset=["shipping_id"], keep="last")
            .copy()
        )
        dim_shipping["JOB_RUN"] = self.job_run

        fact_listings = base_df[
            [
                "item_id",
                "seller_id",
                "shipping_id",
                "currency_id",
                "price_local",
                "price_usd",
                "exchange_rate",
                "sold_quantity",
                "available_quantity",
                "has_warranty",
            ]
        ].copy()
        fact_listings["seller_id"] = pd.to_numeric(
            fact_listings["seller_id"], errors="coerce"
        ).astype("Int64")
        fact_listings["price_local"] = pd.to_numeric(
            fact_listings["price_local"], errors="coerce"
        )
        fact_listings["price_usd"] = pd.to_numeric(
            fact_listings["price_usd"], errors="coerce"
        )
        fact_listings["exchange_rate"] = pd.to_numeric(
            fact_listings["exchange_rate"], errors="coerce"
        )
        fact_listings["sold_quantity"] = pd.to_numeric(
            fact_listings["sold_quantity"], errors="coerce"
        ).astype("Int64")
        fact_listings["available_quantity"] = pd.to_numeric(
            fact_listings["available_quantity"], errors="coerce"
        ).astype("Int64")
        fact_listings["has_warranty"] = fact_listings["has_warranty"].astype("boolean")
        fact_listings["data_source"] = self.data_source
        fact_listings["is_active"] = True
        fact_listings["JOB_RUN"] = self.job_run

        tables = {
            "dim_currencies": dim_currencies,
            "dim_items": dim_items,
            "dim_sellers": dim_sellers,
            "dim_shipping": dim_shipping,
            "fact_listings": fact_listings,
        }

        self._validate_integrity(tables)
        logger.info(
            "Transformação concluída (%s): %d itens na fact_listings, %d vendedores, %d métodos de envio.",
            self.data_source,
            len(fact_listings),
            len(dim_sellers),
            len(dim_shipping),
        )
        return tables