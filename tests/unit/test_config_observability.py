# SPDX-License-Identifier: MIT-0
"""Configuration validation and safe observability behavior."""

from __future__ import annotations

import importlib

import pytest

from finding_processor import observability
from finding_processor.config import ConfigurationError, load_settings


def test_invalid_runtime_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IDEMPOTENCY_EXPIRY_SECONDS", "not-an-integer")
    with pytest.raises(ConfigurationError, match="invalid_runtime_configuration"):
        load_settings()


def test_metric_failure_is_safe(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def fail_metric(**kwargs: object) -> None:
        del kwargs
        raise RuntimeError("untrusted metric provider detail")

    monkeypatch.setattr(observability.metrics, "add_metric", fail_metric)
    assert observability.metric("FindingsReceived") is False
    assert "metric_emission_failed" in caplog.text
    assert "untrusted metric provider detail" not in caplog.text


def test_metrics_are_separated_by_deployment(monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        with monkeypatch.context() as patch:
            patch.setenv("POWERTOOLS_SERVICE_NAME", "security-hub-workflow-staging-processor")
            module = importlib.reload(observability)
            assert module.metrics.service == "security-hub-workflow-staging-processor"
            assert module.logger.service == "security-hub-workflow-staging-processor"
    finally:
        importlib.reload(observability)
