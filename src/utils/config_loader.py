from pathlib import Path
from typing import Any, Dict, Optional, Union

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.yaml"


def _validate_config(config: Any) -> Dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("Arquivo de configuração inválido: esperado um mapeamento YAML.")

    required_sections = ("api", "extraction", "bigquery")
    for section in required_sections:
        if section not in config or not isinstance(config[section], dict):
            raise ValueError(f"Seção obrigatória ausente ou inválida no config.yaml: '{section}'.")

    api_cfg = config["api"]
    for key in ("base_url", "site_id", "endpoints"):
        if not api_cfg.get(key):
            raise ValueError(f"Chave obrigatória ausente em 'api': '{key}'.")

    if not isinstance(api_cfg["endpoints"], dict):
        raise ValueError("Chave 'api.endpoints' deve ser um mapeamento.")

    for ep in ("search", "items", "currencies", "currency_conversions"):
        if not api_cfg["endpoints"].get(ep):
            raise ValueError(f"Endpoint obrigatório ausente em 'api.endpoints': '{ep}'.")

    ext_cfg = config["extraction"]
    if not ext_cfg.get("search_query"):
        raise ValueError("Chave obrigatória ausente em 'extraction': 'search_query'.")

    pagination_limit = ext_cfg.get("pagination_limit", 50)
    if not isinstance(pagination_limit, int) or pagination_limit <= 0 or pagination_limit > 50:
        raise ValueError("'extraction.pagination_limit' deve ser um inteiro entre 1 e 50.")

    max_records = ext_cfg.get("max_records", 500)
    if not isinstance(max_records, int) or max_records <= 0:
        raise ValueError("'extraction.max_records' deve ser um inteiro positivo.")

    bq_cfg = config["bigquery"]
    if not bq_cfg.get("dataset_id"):
        raise ValueError("Chave obrigatória ausente em 'bigquery': 'dataset_id'.")

    return config


def load_config(config_path: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Carrega e valida as configurações do pipeline a partir de config/config.yaml."""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {path}")

    with path.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    return _validate_config(config)