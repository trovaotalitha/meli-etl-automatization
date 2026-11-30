import logging
import os
from typing import Any, Dict, List, Optional

import requests

from src.utils.http_client import build_retry_session

logger = logging.getLogger(__name__)

HTTP_ERROR_BODY_MAX_CHARS = 300
DEFAULT_ITEM_ATTRIBUTES = (
    "id,title,price,currency_id,condition,permalink,seller_id,"
    "shipping,warranty,sale_terms,sold_quantity,available_quantity"
)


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
            client_id=os.getenv("MELI_CLIENT_ID"),
            client_secret=os.getenv("MELI_CLIENT_SECRET"),
            base_url=self.base_url,
            timeout_seconds=self.timeout,
        )

    @staticmethod
    def _parse_conversion_rate(conv: Any) -> Optional[float]:
        """Extrai a taxa de conversão de forma defensiva (suporta 'rate' ou 'ratio')."""
        if not isinstance(conv, dict):
            return None

        raw_rate = conv.get("rate")
        if raw_rate is None:
            raw_rate = conv.get("ratio")

        if raw_rate is None:
            return None

        try:
            rate = float(raw_rate)
        except (TypeError, ValueError):
            return None

        return rate if rate > 0 else None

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
            status_code = exc.response.status_code if exc.response is not None else "N/A"
            body_preview = (
                exc.response.text[:HTTP_ERROR_BODY_MAX_CHARS]
                if exc.response is not None and exc.response.text
                else str(exc)
            )
            logger.error(
                "Erro HTTP %s ao acessar %s: %s",
                status_code,
                url,
                body_preview,
            )
            raise
        except requests.exceptions.RequestException as exc:
            logger.error("Erro de conexão ao acessar %s: %s", url, exc)
            raise

    def get_currencies(self) -> List[Dict[str, Any]]:
        """Obtém o catálogo completo de moedas (/currencies)."""
        endpoint = self.api_cfg["endpoints"]["currencies"]
        logger.info("Extraindo catálogo de moedas...")
        data = self._get(endpoint)
        logger.info("Total de moedas extraídas: %d", len(data))
        return data

    def get_currency_conversion(
        self, from_currency: str, to_currency: str
    ) -> Dict[str, Any]:
        """Obtém a taxa de conversão entre duas moedas (/currency_conversions/search)."""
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
        """Busca publicações com paginação fixa de 50 registros (/search)."""
        site_id = self.api_cfg["site_id"]
        endpoint = self.api_cfg["endpoints"]["search"].format(site_id=site_id)

        limit = self.ext_cfg.get("pagination_limit", 50)
        max_records = self.ext_cfg.get("max_records", 500)
        query = self.ext_cfg["search_query"]
        category_id = self.ext_cfg.get("category_id")
        condition = self.ext_cfg.get("condition", "new")

        all_results: List[Dict[str, Any]] = []
        offset = 0

        logger.info(
            "Iniciando busca por '%s' (category=%s, condition=%s, limit=%d, max_records=%d)...",
            query,
            category_id or "all",
            condition,
            limit,
            max_records,
        )

        while offset < max_records:
            params: Dict[str, Any] = {
                "q": query,
                "limit": limit,
                "offset": offset,
            }
            if category_id:
                params["category"] = category_id
            if condition:
                params["condition"] = condition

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
        """Busca detalhes dos itens em lotes (multiget de até 20 IDs) (/items)."""
        endpoint = self.api_cfg["endpoints"]["items"]
        batch_size = self.ext_cfg.get("items_multiget_batch", 20)
        attributes = self.ext_cfg.get("items_attributes", DEFAULT_ITEM_ATTRIBUTES)
        unique_ids = list(dict.fromkeys(item_ids))

        detailed_items: List[Dict[str, Any]] = []
        logger.info(
            "Buscando detalhes de %d itens únicos em lotes de %d...",
            len(unique_ids),
            batch_size,
        )

        for i in range(0, len(unique_ids), batch_size):
            batch = unique_ids[i : i + batch_size]
            params: Dict[str, Any] = {"ids": ",".join(batch)}
            if attributes:
                params["attributes"] = attributes

            response_batch = self._get(endpoint, params=params)

            for idx, entry in enumerate(response_batch):
                body = entry.get("body")
                if entry.get("code") == 200 and isinstance(body, dict):
                    detailed_items.append(body)
                else:
                    fallback_id = batch[idx] if idx < len(batch) else "unknown"
                    failed_id = body.get("id") if isinstance(body, dict) and body.get("id") else fallback_id
                    logger.warning(
                        "Falha ao obter detalhes do item %s no lote: status=%s",
                        failed_id,
                        entry.get("code"),
                    )

        logger.info("Detalhes coletados com sucesso para %d itens.", len(detailed_items))
        return detailed_items

    def extract_all(self) -> Dict[str, Any]:
        """Orquestra toda a etapa de extração e retorna os payloads brutos."""
        search_results = self.search_items()
        item_ids = [item["id"] for item in search_results if "id" in item]

        items_details = self.get_items_details(item_ids) if item_ids else []
        currencies = self.get_currencies()

        target_currency = self.ext_cfg.get("target_currency", "USD")
        found_currencies = {
            item.get("currency_id")
            for item in (*search_results, *items_details)
            if item.get("currency_id")
        }

        conversions: Dict[str, Optional[float]] = {}
        for curr in sorted(found_currencies):
            conv = self.get_currency_conversion(curr, target_currency)
            rate = self._parse_conversion_rate(conv)
            if rate is None:
                logger.warning(
                    "Taxa de câmbio ausente ou inválida na resposta de %s -> %s: %s",
                    curr,
                    target_currency,
                    conv,
                )
            conversions[curr] = rate

        return {
            "search_results": search_results,
            "items_details": items_details,
            "currencies": currencies,
            "conversions": conversions,
        }