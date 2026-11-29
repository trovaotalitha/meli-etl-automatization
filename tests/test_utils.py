import pytest

from src.utils.config_loader import load_config
from src.utils.http_client import build_retry_session
from src.utils.transform_helpers import extract_warranty, generate_shipping_id


# --- config_loader ---

def test_load_config_success(tmp_path):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("api:\n  site_id: MLA\n", encoding="utf-8")

    result = load_config(str(cfg_file))
    assert result == {"api": {"site_id": "MLA"}}


def test_load_config_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_config("caminho/inexistente/config.yaml")


# --- http_client ---

def test_build_retry_session_with_token():
    session = build_retry_session(max_retries=3, access_token="TOKEN_123")
    assert session.headers["Authorization"] == "Bearer TOKEN_123"
    assert session.headers["Accept"] == "application/json"


def test_build_retry_session_without_token(caplog):
    session = build_retry_session(max_retries=2, access_token=None)
    assert "Authorization" not in session.headers
    assert "MELI_ACCESS_TOKEN não definido" in caplog.text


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
        ({"warranty": None, "sale_terms": []}, False, None),
        ({}, False, None),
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