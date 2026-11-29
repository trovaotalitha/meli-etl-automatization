import logging
import os
from typing import Any, Dict, List, Optional

import requests

from src.utils.http_client import build_retry_session

logger = logging.getLogger(__name__)


class MeliExtractor:
    """Cliente responsável pela extração de dados das APIs do Mercado Livre."""

    def __init__(self, config: Dict[str, Any]) -> None:
        self.api_cfg = config["api"]
        self.ext_cfg = config["extraction"]
        self.base_url = self.api_cfg["base_url"].rstrip("/")
        self.timeout = self.api_cfg.get("timeout_seconds", 15)
        self.session = build_retry_session(
            max_retries=self.api_cfg.get("max_retries", 3),
            access_token=os.getenv("MELI_ACCESS_TOKEN"),
        )

    def _get(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        url = f"{self.base_url}{endpoint}"
        try:
            response = self.session.get(
                url,
                params=params,
                headers=extra_headers,
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.HTTPError as exc:
            logger.error(
                "Erro HTTP %s ao acessar %s: %s",
                exc.response.status_code if exc.response is not None else "N/A",
                url,
                exc.response.text if exc.response is not None else str(exc),
            )
            raise
        except requests.exceptions.RequestException as exc:
            logger.error("Erro de conexão ao acessar %s: %s", url, exc)
            raise

    def get_currencies(self) -> List[Dict[str, Any]]:
        endpoint = self.api_cfg["endpoints"]["currencies"]
        logger.info("Extraindo catálogo de moedas...")
        data = self._get(endpoint)
        logger.info("Total de moedas extraídas: %d", len(data))
        return data

    def get_currency_conversion(
        self, from_currency: str, to_currency: str
    ) -> Dict[str, Any]:
        if from_currency == to_currency:
            return {
                "currency_base": from_currency,
                "currency_quote": to_currency,
                "rate": 1.0,
                "inv_rate": 1.0,
            }

        endpoint = self.api_cfg["endpoints"]["currency_conversions"]
        params = {"from": from_currency, "to": to_currency}
        extra_headers = {"x-format-new": "true"}

        logger.info("Consultando conversão de %s para %s...", from_currency, to_currency)
        return self._get(endpoint, params=params, extra_headers=extra_headers)

    def search_items(self) -> List[Dict[str, Any]]:
        site_id = self.api_cfg["site_id"]
        endpoint = self.api_cfg["endpoints"]["search"].format(site_id=site_id)

        limit = self.ext_cfg.get("pagination_limit", 50)
        max_records = self.ext_cfg.get("max_records", 500)
        query = self.ext_cfg["search_query"]
        condition = self.ext_cfg.get("condition", "new")

        all_results: List[Dict[str, Any]] = []
        offset = 0

        logger.info(
            "Iniciando busca por '%s' (condition=%s, limit=%d, max_records=%d)...",
            query,
            condition,
            limit,
            max_records,
        )

        while offset < max_records:
            params = {
                "q": query,
                "condition": condition,
                "limit": limit,
                "offset": offset,
            }
            payload = self._get(endpoint, params=params)
            results = payload.get("results", [])

            if not results:
                logger.info("Sem mais resultados no offset %d. Encerrando paginação.", offset)
                break

            all_results.extend(results)
            total_available = payload.get("paging", {}).get("total", 0)
            offset += limit

            logger.info(
                "Coletados %d registros (total disponível na API: %d).",
                len(all_results),
                total_available,
            )

            if offset >= total_available:
                break

        return all_results[:max_records]

    def get_items_details(self, item_ids: List[str]) -> List[Dict[str, Any]]:
        endpoint = self.api_cfg["endpoints"]["items"]
        batch_size = self.ext_cfg.get("items_multiget_batch", 20)
        unique_ids = list(dict.fromkeys(item_ids))

        detailed_items: List[Dict[str, Any]] = []
        logger.info(
            "Buscando detalhes de %d itens únicos em lotes de %d...",
            len(unique_ids),
            batch_size,
        )

        for i in range(0, len(unique_ids), batch_size):
            batch = unique_ids[i : i + batch_size]
            params = {"ids": ",".join(batch)}
            response_batch = self._get(endpoint, params=params)

            for entry in response_batch:
                if entry.get("code") == 200 and "body" in entry:
                    detailed_items.append(entry["body"])
                else:
                    logger.warning(
                        "Falha ao obter detalhes de um item no lote: status=%s",
                        entry.get("code"),
                    )

        logger.info("Detalhes coletados com sucesso para %d itens.", len(detailed_items))
        return detailed_items

    def extract_all(self) -> Dict[str, Any]:
        search_results = self.search_items()
        item_ids = [item["id"] for item in search_results if "id" in item]

        items_details = self.get_items_details(item_ids) if item_ids else []
        currencies = self.get_currencies()

        target_currency = self.ext_cfg.get("target_currency", "USD")
        found_currencies = {
            item.get("currency_id")
            for item in search_results
            if item.get("currency_id")
        }

        conversions: Dict[str, float] = {}
        for curr in found_currencies:
            conv = self.get_currency_conversion(curr, target_currency)
            conversions[curr] = float(conv["rate"])

        return {
            "search_results": search_results,
            "items_details": items_details,
            "currencies": currencies,
            "conversions": conversions,
        }