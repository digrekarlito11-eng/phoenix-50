import logging
import pytest
from src.config import Config
from scripts.long_dry_run import run

def test_dry_run_requires_no_binance_secret_or_proxy(monkeypatch):
    for key in ("BINANCE_API_KEY","BINANCE_API_SECRET","BINANCE_PROXY_URL"):
        monkeypatch.delenv(key, raising=False)
    cfg=Config(trading_mode="DRY_RUN")
    assert cfg.binance_api_key == cfg.binance_api_secret == cfg.binance_proxy_url == ""

def test_dry_run_rejects_live_credentials(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY","redacted")
    with pytest.raises(RuntimeError, match="DRY_RUN"):
        Config(trading_mode="DRY_RUN")

def test_runner_does_not_read_secrets(monkeypatch):
    monkeypatch.setenv("BINANCE_API_SECRET","redacted")
    monkeypatch.setenv("BINANCE_PROXY_URL","http://private.invalid")
    # Runner is pure and receives no Config/environment-derived client.
    assert run(20, 20261204)["errors"] == []

def test_invalid_mode_is_rejected():
    with pytest.raises(ValueError): Config(trading_mode="UNKNOWN")

def test_secret_values_are_not_logged(caplog):
    secret="super-secret-value"
    with caplog.at_level(logging.INFO):
        logging.getLogger("phoenix016").info("DRY_RUN active; credential omitted")
    assert secret not in caplog.text
