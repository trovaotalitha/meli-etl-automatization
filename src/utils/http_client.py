import logging
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.mercadolibre.com"
HTTP_ERROR_BODY_MAX_CHARS = 300


def fetch_oauth_token(
    client_id: str,
    client_secret: str,
    base_url: str = DEFAULT_BASE_URL,
    timeout_seconds: int = 15,
    session: Optional[requests.Session] = None,
) -> str:
    """Obtém um access_token OAuth via fluxo client_credentials (/oauth/token)."""
    token_url = f"{base_url.rstrip('/')}/oauth/token"
    http = session or requests.Session()

    payload = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    logger.info("Solicitando token OAuth via client_credentials em %s...", token_url)
    try:
        response = http.post(
            token_url,
            data=payload,
            headers=headers,
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else "N/A"
        body_preview = (
            exc.response.text[:HTTP_ERROR_BODY_MAX_CHARS]
            if exc.response is not None and exc.response.text
            else str(exc)
        )
        logger.error(
            "Erro HTTP %s ao obter token OAuth em %s: %s",
            status_code,
            token_url,
            body_preview,
        )
        raise
    except requests.exceptions.RequestException as exc:
        logger.error("Erro de conexão ao obter token OAuth em %s: %s", token_url, exc)
        raise

    token = data.get("access_token") if isinstance(data, dict) else None
    if not token:
        raise ValueError("Resposta de /oauth/token não contém o campo 'access_token'.")

    logger.info("Token OAuth obtido com sucesso via client_credentials.")
    return str(token)


def build_retry_session(
    max_retries: int = 3,
    access_token: Optional[str] = None,
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    base_url: str = DEFAULT_BASE_URL,
    timeout_seconds: int = 15,
) -> requests.Session:
    """Cria uma sessão HTTP com retry (backoff exponencial) e autenticação OAuth."""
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

    resolved_token = access_token.strip() if access_token else None
    if not resolved_token and client_id and client_secret:
        resolved_token = fetch_oauth_token(
            client_id=client_id.strip(),
            client_secret=client_secret.strip(),
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            session=session,
        )

    headers = {"Accept": "application/json"}
    if resolved_token:
        headers["Authorization"] = f"Bearer {resolved_token}"
    else:
        logger.warning(
            "MELI_ACCESS_TOKEN não definido (nem MELI_CLIENT_ID/MELI_CLIENT_SECRET). "
            "Requisições autenticadas podem retornar 401/403."
        )

    session.headers.update(headers)
    return session