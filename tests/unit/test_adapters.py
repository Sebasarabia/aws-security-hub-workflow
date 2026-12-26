# SPDX-License-Identifier: MIT-0
"""Adapter and envelope behavior."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from finding_processor import adapters
from finding_processor.adapters import adapt_event
from finding_processor.exceptions import FindingValidationError
from finding_processor.models import NormalizedFinding, SchemaFamily, SeverityLabel

ROOT = Path(__file__).parents[2]


def fixture(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def test_valid_ocsf() -> None:
    result = adapt_event(fixture("fixtures/ocsf/high-severity.json"))
    assert result.schema_family is SchemaFamily.OCSF
    assert result.severity_label is SeverityLabel.HIGH
    assert result.is_synthetic is True
    assert result.account_id == "000000000000"


def test_valid_asff() -> None:
    result = adapt_event(fixture("fixtures/asff/high-severity.json"))
    assert result.schema_family is SchemaFamily.ASFF
    assert result.severity_label is SeverityLabel.HIGH
    assert result.is_synthetic is True


@pytest.mark.parametrize("field", ["id", "source", "account", "time", "detail", "region"])
def test_missing_envelope_field(field: str) -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    del event[field]
    with pytest.raises(FindingValidationError, match="envelope_missing"):
        adapt_event(event)


@pytest.mark.parametrize(
    ("field", "value"),
    [("id", ""), ("detail-type", 1), ("account", "not-an-account"), ("time", None), ("region", [])],
)
def test_invalid_envelope_scalar(field: str, value: object) -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    event[field] = value
    with pytest.raises(FindingValidationError, match="envelope_invalid_field"):
        adapt_event(event)


@pytest.mark.parametrize("findings", [[], [{}, {}], "bad", ["bad"]])
def test_invalid_finding_collection(findings: object) -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    event["detail"]["findings"] = findings
    with pytest.raises(FindingValidationError):
        adapt_event(event)


def test_unknown_family_and_source() -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    event["detail-type"] = "Other"
    with pytest.raises(FindingValidationError, match="unknown_event_family"):
        adapt_event(event)
    event["source"] = "example.synthetic"
    with pytest.raises(FindingValidationError, match="not_supported"):
        adapt_event(event)


@pytest.mark.parametrize("family,id_field", [("ocsf", "uid"), ("asff", "Id")])
def test_missing_finding_id(family: str, id_field: str) -> None:
    event = fixture(f"fixtures/{family}/high-severity.json")
    finding = event["detail"]["findings"][0]
    if family == "ocsf":
        del finding["finding_info"][id_field]
    else:
        del finding[id_field]
    with pytest.raises(FindingValidationError, match="missing_finding_id"):
        adapt_event(event)


def test_asff_missing_and_invalid_timestamps() -> None:
    event = fixture("fixtures/asff/high-severity.json")
    del event["detail"]["findings"][0]["UpdatedAt"]
    with pytest.raises(FindingValidationError, match="missing_timestamp"):
        adapt_event(event)
    event = fixture("fixtures/asff/high-severity.json")
    event["detail"]["findings"][0]["CreatedAt"] = "not-time"
    with pytest.raises(FindingValidationError, match="invalid_asff_created_time"):
        adapt_event(event)


def test_unknown_severity_and_oversized_text_are_safe() -> None:
    event = fixture("fixtures/asff/high-severity.json")
    finding = event["detail"]["findings"][0]
    finding["Severity"]["Label"] = "IMPOSSIBLE"
    finding["Title"] = "x" * 10000
    finding["Description"] = "y" * 10000
    result = adapt_event(event)
    assert result.severity_label is SeverityLabel.UNKNOWN
    assert len(result.title) == 512
    assert len(result.description or "") == 4096


def test_ocsf_numeric_timestamp_and_severity() -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    finding = event["detail"]["findings"][0]
    finding.pop("severity")
    finding["severity_id"] = 5
    finding["finding_info"]["modified_time_dt"] = None
    finding["time"] = 1783944000000
    result = adapt_event(event)
    assert result.severity_label is SeverityLabel.CRITICAL
    assert result.updated_at is not None


def test_ocsf_invalid_optional_shapes_and_values() -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    finding = event["detail"]["findings"][0]
    finding["severity"] = "not-known"
    finding["severity_id"] = "not-a-number"
    finding["metadata"]["product"] = "not-an-object"
    finding["resources"] = []
    result = adapt_event(event)
    assert result.severity_label is SeverityLabel.UNKNOWN
    assert result.resource_identifier is None

    finding["finding_info"]["created_time_dt"] = "invalid"
    with pytest.raises(FindingValidationError, match="invalid_ocsf_created_time"):
        adapt_event(event)


def test_ocsf_missing_title_and_event_time() -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    del event["detail"]["findings"][0]["finding_info"]["title"]
    with pytest.raises(FindingValidationError, match="missing_title"):
        adapt_event(event)

    event = fixture("fixtures/ocsf/high-severity.json")
    event["time"] = None
    with pytest.raises(FindingValidationError, match="envelope_invalid_field"):
        adapt_event(event)


@pytest.mark.parametrize(
    ("fields", "workflow_status", "record_state"),
    [
        ({"status": "In Progress"}, "IN_PROGRESS", "ACTIVE"),
        ({"status": "In Process"}, "IN_PROGRESS", "ACTIVE"),
        ({"status_id": 2}, "IN_PROGRESS", "ACTIVE"),
        ({"status_id": 3, "status": "New"}, "SUPPRESSED", "ACTIVE"),
        ({"status_id": "3.0000000000000001", "status": "New"}, "NEW", "ACTIVE"),
        ({"status_id": 4}, "RESOLVED", "ACTIVE"),
        ({"status_id": 5}, "ARCHIVED", "ARCHIVED"),
        ({"status": "Archived"}, "ARCHIVED", "ARCHIVED"),
        ({"status_id": 6}, "DELETED", "DELETED"),
        ({"status_id": 0, "status": "Unknown"}, "UNKNOWN", "ACTIVE"),
        ({"status_id": 0, "status": "Resolved"}, "UNKNOWN", "ACTIVE"),
        ({"status_id": 99, "status": "Other"}, "OTHER", "ACTIVE"),
        ({}, "NEW", "ACTIVE"),
    ],
)
def test_ocsf_status_normalization(fields: dict, workflow_status: str, record_state: str) -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    finding = event["detail"]["findings"][0]
    del finding["status"]
    finding.update(fields)
    result = adapt_event(event)
    assert (result.workflow_status, result.record_state) == (workflow_status, record_state)


@pytest.mark.parametrize(
    ("fields", "label"),
    [
        ({"severity_id": 6}, SeverityLabel.CRITICAL),
        ({"severity": "Fatal"}, SeverityLabel.CRITICAL),
        ({"severity": "Unknown", "severity_id": 5}, SeverityLabel.CRITICAL),
        ({"severity": "Critical", "severity_id": -1}, SeverityLabel.CRITICAL),
        ({"severity": "Critical", "severity_id": 101}, SeverityLabel.CRITICAL),
        ({"severity": "Low", "severity_id": 6}, SeverityLabel.CRITICAL),
        ({"severity": "Critical", "severity_id": 1}, SeverityLabel.CRITICAL),
        ({"severity_id": "5"}, SeverityLabel.CRITICAL),
        ({"severity_id": "nan"}, SeverityLabel.UNKNOWN),
        ({"severity_id": "inf"}, SeverityLabel.UNKNOWN),
        ({"severity_id": 10**400}, SeverityLabel.UNKNOWN),
        ({"severity_id": 4.7}, SeverityLabel.UNKNOWN),
        ({"severity_id": True}, SeverityLabel.UNKNOWN),
        ({"severity_id": 99}, SeverityLabel.UNKNOWN),
    ],
)
def test_ocsf_severity_normalization(fields: dict, label: SeverityLabel) -> None:
    event = fixture("fixtures/ocsf/high-severity.json")
    finding = event["detail"]["findings"][0]
    del finding["severity"], finding["severity_id"]
    finding.update(fields)
    assert adapt_event(event).severity_label is label


@pytest.mark.parametrize("score", [-1, 101, 10**400, "70", True, None])
def test_asff_unusable_score_keeps_finding(score: object) -> None:
    event = fixture("fixtures/asff/high-severity.json")
    event["detail"]["findings"][0]["Severity"] = {"Label": "CRITICAL", "Normalized": score}
    result = adapt_event(event)
    assert result.severity_label is SeverityLabel.CRITICAL
    assert result.severity_score in {None, 70.0}


def test_model_validation_failure_is_a_safe_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    def invalid(finding: object, **kwargs: object) -> NormalizedFinding:
        del finding, kwargs
        return NormalizedFinding.model_validate({"title": "untrusted detail"})

    monkeypatch.setattr(adapters, "adapt_ocsf", invalid)
    with pytest.raises(FindingValidationError, match=r"^finding_failed_normalization$") as error:
        adapt_event(fixture("fixtures/ocsf/high-severity.json"))
    assert error.value.__cause__ is None


def test_empty_findings_fixture_reaches_the_findings_check() -> None:
    with pytest.raises(FindingValidationError, match="exactly_one_finding"):
        adapt_event(fixture("fixtures/invalid/empty-findings.json"))
