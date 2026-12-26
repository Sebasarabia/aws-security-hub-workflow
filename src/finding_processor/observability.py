# SPDX-License-Identifier: MIT-0
"""Low-cardinality structured observability using Embedded Metric Format."""

from __future__ import annotations

import os

from aws_lambda_powertools import Logger, Metrics
from aws_lambda_powertools.metrics import MetricUnit

# Terraform sets the service to the function name so each deployment has its own metrics.
SERVICE_NAME = os.getenv("POWERTOOLS_SERVICE_NAME", "finding-processor")
METRICS_NAMESPACE = os.getenv("POWERTOOLS_METRICS_NAMESPACE", "SecurityHubWorkflow")

logger = Logger(service=SERVICE_NAME, utc=True, use_rfc3339=True)
metrics = Metrics(namespace=METRICS_NAMESPACE, service=SERVICE_NAME)


def metric(name: str, value: float = 1, unit: MetricUnit = MetricUnit.Count) -> bool:
    """Emit a metric without making observability failure change the workflow decision."""
    try:
        metrics.add_metric(name=name, unit=unit, value=value)
    except Exception:  # Metrics are non-critical; never expose provider exception content.
        logger.warning("metric_emission_failed", extra={"metric_name": name})
        return False
    return True
