from datetime import datetime
from unittest.mock import patch

from main import run_pipeline


def test_run_pipeline_orchestration(sample_config):
    with (
        patch("main.load_dotenv") as mock_dotenv,
        patch("main.load_config", return_value=sample_config) as mock_cfg,
        patch("main.MeliExtractor") as mock_ext_cls,
        patch("main.MeliTransformer") as mock_trf_cls,
        patch("main.BigQueryLoader") as mock_load_cls,
    ):
        mock_ext_cls.return_value.extract_all.return_value = {"raw": True}
        mock_trf_cls.return_value.transform_all.return_value = {"tables": True}

        run_pipeline()

        mock_dotenv.assert_called_once()
        mock_cfg.assert_called_once()
        mock_ext_cls.assert_called_once_with(sample_config)
        mock_ext_cls.return_value.extract_all.assert_called_once()

        # Garante que job_run passado ao transformer é datetime UTC naive
        _, kwargs = mock_trf_cls.call_args
        assert isinstance(kwargs["job_run"], datetime)
        assert kwargs["job_run"].tzinfo is None

        mock_trf_cls.return_value.transform_all.assert_called_once_with({"raw": True})
        mock_load_cls.assert_called_once_with(sample_config)
        mock_load_cls.return_value.load_all.assert_called_once_with({"tables": True})