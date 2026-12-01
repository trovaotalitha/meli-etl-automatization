from unittest.mock import MagicMock, patch

import pytest
import requests
import yaml

from src.utils.config_loader import load_config
from src.utils.http_client import build_retry_session, fetch_oauth_token
from src.utils.transform_helpers import extract_warranty, generate_shipping_id


# --- config_loader ---

def test_load_config_success(tmp_path, sample_config):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(yaml.safe_dump(sample_config), encoding="utf-8")

    result = load_config(str(cfg_file))
    assert result["api"]["site_id"] == "MLA"
    assert result["extraction"]["search_query"] == "Samsung Galaxy S24"
    assert result["bigquery"]["dataset_id"] == "meli_etl_test"


def test_load_config_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_config("caminho/inexistente/config.yaml")


def test_load_config_missing_required_section_raises(tmp_path):
    cfg_file = tmp_path / "invalid_config.yaml"
    cfg_file.write_text("api:\n  site_id: MLA\n", encoding="utf-8")

    with pytest.raises(ValueError, match="extraction"):
        load_config(str(cfg_file))


# --- http_client ---

def test_build_retry_session_with_token():
    session = build_retry_session(max_retries=3, access_token="TOKEN_123")
    assert session.headers["Authorization"] == "Bearer TOKEN_123"
    assert session.headers["Accept"] == "application/json"


def test_build_retry_session_without_token(caplog):
    session = build_retry_session(max_retries=2, access_token=None)
    assert "Authorization" not in session.headers
    assert "MELI_ACCESS_TOKEN não definido" in caplog.text


def test_build_retry_session_with_client_credentials():
    mock_response = MagicMock()
    mock_response.json.return_value = {"access_token": "OAUTH_TOKEN_XYZ"}
    mock_response.raise_for_status.return_value = None

    with patch("requests.Session.post", return_value=mock_response) as mock_post:
        session = build_retry_session(
            max_retries=2,
            access_token=None,
            client_id="APP_123",
            client_secret="SECRET_456",
        )

    assert session.headers["Authorization"] == "Bearer OAUTH_TOKEN_XYZ"
    mock_post.assert_called_once()


def test_fetch_oauth_token_missing_access_token():
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.json.return_value = {"token_type": "bearer"}
    mock_response.raise_for_status.return_value = None
    mock_session.post.return_value = mock_response

    with pytest.raises(ValueError, match="access_token"):
        fetch_oauth_token("APP_123", "SECRET_456", session=mock_session)


def test_fetch_oauth_token_http_error():
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 401
    mock_response.text = "invalid_client"
    mock_response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=mock_response
    )
    mock_session.post.return_value = mock_response

    with pytest.raises(requests.exceptions.HTTPError):
        fetch_oauth_token("APP_123", "WRONG_SECRET", session=mock_session)


# --- transform_helpers ---

@pytest.mark.parametrize(
    "item_detail,expected_flag,expected_desc",
    [
        ({"warranty": "Garantía de fábrica: 12 meses"}, True, "Garantía de fábrica: 12 meses"),
        ({"warranty": "Sin garantía"}, False, "Sin garantía"),
        ({"warranty": "No tiene"}, False, "No tiene"),
        (
            {
                "warranty": None,
                "sale_terms": [
                    {"id": "WARRANTY_TYPE", "value_name": "Garantía del vendedor"},
                    {"id": "WARRANTY_TIME", "value_name": "6 meses"},
                ],
            },
            True,
            "Garantía del vendedor - 6 meses",
        ),
        ({"warranty": None, "sale_terms": []}, None, None),
        ({}, None, None),
    ],
)
def test_extract_warranty(item_detail, expected_flag, expected_desc):
    has_warranty, desc = extract_warranty(item_detail)
    assert has_warranty is expected_flag
    assert desc == expected_desc


def test_generate_shipping_id_is_deterministic():
    hash_1 = generate_shipping_id("me2", "fulfillment", True, False)
    hash_2 = generate_shipping_id("me2", "fulfillment", True, False)
    hash_3 = generate_shipping_id("me2", "drop_off", True, False)

    assert hash_1 == hash_2
    assert hash_1 != hash_3
    assert len(hash_1) == 32