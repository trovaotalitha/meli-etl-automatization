from pathlib import Path
from typing import Any, Dict

import yaml


def load_config(config_path: str = "config/config.yaml") -> Dict[str, Any]:
    """Carrega e retorna o dicionário de configurações a partir do arquivo YAML."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {config_path}")
    with path.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)