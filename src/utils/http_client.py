import logging
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)


def build_retry_session(
    max_retries: int = 3,
    access_token: Optional[str] = None,
) -> requests.Session:
    """Cria uma sessão HTTP com retry automático (backoff exponencial) e headers padrão."""
    session = requests.Session()
    retries = Retry(
        total=max_retries,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retries)
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    headers = {"Accept": "application/json"}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    else:
        logger.warning(
            "MELI_ACCESS_TOKEN não definido. Requisições autenticadas podem retornar 401/403."
        )

    session.headers.update(headers)
    return session