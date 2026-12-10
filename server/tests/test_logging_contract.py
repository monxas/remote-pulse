"""Contract for the server's structured logs consumed by Loki."""

import json
import logging
from datetime import datetime, timedelta

import pytest

from rp_server.routers import admin


def test_structured_logging_contract(caplog: pytest.LogCaptureFixture) -> None:
    # conftest imports rp_server.main, which configures this logger's processors.
    with caplog.at_level(logging.INFO, logger=admin.__name__):
        admin.logger.info("contract_info")
        try:
            raise ValueError("contract failure")
        except ValueError:
            admin.logger.exception("contract_error")

    info, error = map(json.loads, caplog.messages)
    assert info["event"] == "contract_info"
    assert info["level"] == "info"
    assert error["event"] == "contract_error"
    assert error["level"] == "error"
    for entry in (info, error):
        assert datetime.fromisoformat(entry["timestamp"]).utcoffset() == timedelta(0)

    traceback = error["exception"]
    assert traceback.startswith("Traceback (most recent call last):")
    assert traceback.rstrip().endswith("ValueError: contract failure")
