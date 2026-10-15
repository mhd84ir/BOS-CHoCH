"""Settings and secrets hygiene (plan task E-08; matrix rows "Live disabled by default", "Secrets hygiene")."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from cts.config.settings import REDACTED, Settings, load_settings

SECRET_KEY = "AKIA-TEST-KEY-0123456789"
SECRET_VALUE = "s3cr3t-value-that-must-never-leak"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith("CTS_"):
            monkeypatch.delenv(name, raising=False)


def test_no_env_means_live_disabled_and_no_credentials() -> None:
    s = load_settings(env_file=None)
    assert s.live_trading_enabled is False
    assert s.exchange_sandbox is True
    assert s.exchange_api_key is None and s.exchange_api_secret is None
    assert s.has_exchange_credentials is False
    assert s.data_dir == Path("data") and s.state_dir == Path("state") and s.artifacts_dir == Path("artifacts")


def test_env_prefix_and_types(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTS_LIVE_TRADING_ENABLED", "true")
    monkeypatch.setenv("CTS_DATA_DIR", "/tmp/cts-data")
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")  # wrong prefix: ignored
    s = load_settings(env_file=None)
    assert s.live_trading_enabled is True
    assert s.data_dir == Path("/tmp/cts-data")
    monkeypatch.delenv("CTS_LIVE_TRADING_ENABLED")
    assert load_settings(env_file=None).live_trading_enabled is False


def test_empty_credentials_are_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTS_EXCHANGE_API_KEY", "")
    monkeypatch.setenv("CTS_EXCHANGE_API_SECRET", "")
    s = load_settings(env_file=None)
    assert s.exchange_api_key is None and s.exchange_api_secret is None


def test_secrets_never_appear_in_str_repr_dump_or_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CTS_EXCHANGE_API_KEY", SECRET_KEY)
    monkeypatch.setenv("CTS_EXCHANGE_API_SECRET", SECRET_VALUE)
    s = load_settings(env_file=None)
    assert s.has_exchange_credentials
    assert isinstance(s.exchange_api_key, SecretStr) and isinstance(s.exchange_api_secret, SecretStr)
    assert s.exchange_api_secret.get_secret_value() == SECRET_VALUE  # the only way to read it

    renderings = [str(s), repr(s), s.model_dump_json(), json.dumps(s.safe_dict()), f"{s}", str(s.model_dump())]
    for text in renderings:
        assert SECRET_KEY not in text and SECRET_VALUE not in text, text
    assert s.safe_dict()["exchange_api_secret"] == REDACTED
    assert "exchange_api_secret" not in repr(s)  # repr=False: not even the redacted marker

    logger = logging.getLogger("cts.test.settings")
    records: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(self.format(record))

    handler = _Capture()
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        logger.info("settings loaded: %s", s)
        logger.info("settings loaded: %r", s)
        logger.info("settings loaded: %s", s.safe_dict())
    finally:
        logger.removeHandler(handler)
    joined = "\n".join(records)
    assert records and SECRET_KEY not in joined and SECRET_VALUE not in joined


def test_dotenv_file_is_read_when_given(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("CTS_LIVE_TRADING_ENABLED=true\nCTS_EXCHANGE_API_KEY=from-file\nCTS_LOG_LEVEL=DEBUG\n")
    s = load_settings(env_file=env)
    assert s.live_trading_enabled is True
    assert s.log_level == "DEBUG"
    assert s.exchange_api_key is not None and s.exchange_api_key.get_secret_value() == "from-file"
    assert "from-file" not in repr(s)
    assert load_settings(env_file=None).live_trading_enabled is False


def test_settings_are_frozen() -> None:
    s = load_settings(env_file=None)
    with pytest.raises(ValidationError):  # frozen=True: assignment is a validation error
        s.live_trading_enabled = True  # type: ignore[misc]


def test_env_example_documents_every_field() -> None:
    text = Path(__file__).resolve().parent.parent.joinpath(".env.example").read_text()
    for name in Settings.model_fields:
        assert f"CTS_{name.upper()}=" in text, name
    assert "CTS_LIVE_TRADING_ENABLED=false" in text
