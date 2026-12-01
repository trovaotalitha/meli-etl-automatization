from unittest.mock import MagicMock, patch
import json
from pathlib import Path
import pytest
import requests

from src.services.extract import MeliExtractor

FIXTURES_DIR = Path(__file__).parent / "fixtures"

def _mock_response(json_data, status_code=200):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.text = str(json_data)
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(response=resp)
    else:
        resp.raise_for_status.return_value = None
    return resp


def test_get_http_error(sample_config):
    extractor = MeliExtractor(sample_config)
    with patch.object(extractor.session, "get", return_value=_mock_response({"error": "bad"}, 403)):
        with pytest.raises(requests.exceptions.HTTPError):
            extractor._get("/currencies")


def test_get_connection_error(sample_config):
    extractor = MeliExtractor(sample_config)
    with patch.object(
        extractor.session, "get", side_effect=requests.exceptions.ConnectionError("timeout")
    ):
        with pytest.raises(requests.exceptions.ConnectionError):
            extractor._get("/currencies")


def test_get_currencies(sample_config):
    extractor = MeliExtractor(sample_config)
    payload = [{"id": "ARS", "description": "Peso argentino"}]
    with patch.object(extractor.session, "get", return_value=_mock_response(payload)):
        result = extractor.get_currencies()
    assert result == payload


def test_get_currency_conversion_same_currency(sample_config):
    extractor = MeliExtractor(sample_config)
    with patch.object(extractor.session, "get") as mock_get:
        result = extractor.get_currency_conversion("USD", "USD")
    mock_get.assert_not_called()
    assert result["rate"] == 1.0


def test_get_currency_conversion_different_currency(sample_config):
    extractor = MeliExtractor(sample_config)
    payload = {"currency_base": "ARS", "currency_quote": "USD", "rate": 0.001}
    with patch.object(extractor.session, "get", return_value=_mock_response(payload)) as mock_get:
        result = extractor.get_currency_conversion("ARS", "USD")

    assert result["rate"] == 0.001
    _, kwargs = mock_get.call_args
    assert kwargs["headers"] == {"x-format-new": "true"}


def test_search_items_pagination_and_limit(sample_config):
    extractor = MeliExtractor(sample_config)
    page_1 = {"paging": {"total": 10}, "results": [{"id": "MLA1"}, {"id": "MLA2"}]}
    page_2 = {"paging": {"total": 10}, "results": [{"id": "MLA3"}, {"id": "MLA4"}]}

    with patch.object(
        extractor.session,
        "get",
        side_effect=[_mock_response(page_1), _mock_response(page_2)],
    ):
        results = extractor.search_items()

    assert [r["id"] for r in results] == ["MLA1", "MLA2", "MLA3", "MLA4"]


def test_search_items_stops_on_empty_results(sample_config):
    extractor = MeliExtractor(sample_config)
    empty_page = {"paging": {"total": 10}, "results": []}

    with patch.object(extractor.session, "get", return_value=_mock_response(empty_page)):
        results = extractor.search_items()

    assert results == []


def test_search_items_stops_when_offset_reaches_total(sample_config):
    extractor = MeliExtractor(sample_config)
    page_1 = {"paging": {"total": 2}, "results": [{"id": "MLA1"}, {"id": "MLA2"}]}

    with patch.object(extractor.session, "get", return_value=_mock_response(page_1)) as mock_get:
        results = extractor.search_items()

    assert len(results) == 2
    assert mock_get.call_count == 1


def test_get_items_details_multiget_and_partial_failure(sample_config, caplog):
    extractor = MeliExtractor(sample_config)
    batch_1 = [
        {"code": 200, "body": {"id": "MLA1"}},
        {"code": 404, "body": {}},
    ]
    batch_2 = [
        {"code": 200, "body": {"id": "MLA3"}},
    ]

    with patch.object(
        extractor.session,
        "get",
        side_effect=[_mock_response(batch_1), _mock_response(batch_2)],
    ):
        details = extractor.get_items_details(["MLA1", "MLA1", "MLA2", "MLA3"])

    assert [d["id"] for d in details] == ["MLA1", "MLA3"]
    assert "status=404" in caplog.text


def test_extract_all_full_flow(sample_config):
    extractor = MeliExtractor(sample_config)
    with (
        patch.object(
            extractor,
            "search_items",
            return_value=[{"id": "MLA1", "currency_id": "ARS"}],
        ),
        patch.object(extractor, "get_items_details", return_value=[{"id": "MLA1"}]),
        patch.object(extractor, "get_currencies", return_value=[{"id": "ARS"}]),
        patch.object(extractor, "get_currency_conversion", return_value={"rate": 0.001}),
    ):
        result = extractor.extract_all()

    assert len(result["search_results"]) == 1
    assert len(result["items_details"]) == 1
    assert result["conversions"] == {"ARS": 0.001}

def test_extract_all_with_recorded_contract_fixtures(sample_config, caplog):
    sample_config["extraction"]["category_id"] = "MLA1055"
    search_payload = json.loads((FIXTURES_DIR / "search_response.json").read_text(encoding="utf-8"))
    items_payload = json.loads((FIXTURES_DIR / "items_multiget_response.json").read_text(encoding="utf-8"))
    currencies_payload = json.loads((FIXTURES_DIR / "currencies_response.json").read_text(encoding="utf-8"))
    conversion_payload = json.loads((FIXTURES_DIR / "currency_conversion_response.json").read_text(encoding="utf-8"))

    extractor = MeliExtractor(sample_config)

    with patch.object(
        extractor,
        "_get",
        side_effect=[search_payload, items_payload, currencies_payload, conversion_payload],
    ) as mock_get:
        raw = extractor.extract_all()

    # Verifica envio de category no /search e attributes no multiget
    search_params = mock_get.call_args_list[0].kwargs["params"]
    items_params = mock_get.call_args_list[1].kwargs["params"]
    assert search_params["category"] == "MLA1055"
    assert "attributes" in items_params

    # Verifica que falha parcial no multiget loga o item_id específico
    assert "MLA1400000002" in caplog.text
    assert len(raw["items_details"]) == 1
    assert raw["conversions"]["ARS"] == 0.00095


def test_extract_currency_conversion_missing_rate_returns_none(sample_config, caplog):
    extractor = MeliExtractor(sample_config)
    with patch.object(extractor, "search_items", return_value=[{"id": "MLA1", "currency_id": "ARS"}]), \
         patch.object(extractor, "get_items_details", return_value=[]), \
         patch.object(extractor, "get_currencies", return_value=[]), \
         patch.object(extractor, "get_currency_conversion", return_value={"unexpected": "format"}):
        raw = extractor.extract_all()

    assert raw["conversions"]["ARS"] is None
    assert "Taxa de câmbio ausente ou inválida" in caplog.text