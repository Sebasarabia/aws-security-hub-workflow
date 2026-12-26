# SPDX-License-Identifier: MIT-0
"""OCSF 1.6 adapter for current Security Hub findings."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from finding_processor.exceptions import FindingValidationError
from finding_processor.models import NormalizedFinding, SchemaFamily, SeverityLabel
from finding_processor.sanitization import (
    bounded_score,
    finite_number,
    sanitize_resource_identifier,
    sanitize_text,
)


def _parse_time(value: object, field: str) -> datetime | None:
    if value is None:
        return None
    try:
        if isinstance(value, int | float):
            # OCSF epoch values are milliseconds.
            return datetime.fromtimestamp(float(value) / 1000, tz=UTC)
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError, OverflowError, OSError) as exc:
        raise FindingValidationError(f"invalid_{field}") from exc


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


_SEVERITY_BY_ID = {
    1: SeverityLabel.INFORMATIONAL,
    2: SeverityLabel.LOW,
    3: SeverityLabel.MEDIUM,
    4: SeverityLabel.HIGH,
    5: SeverityLabel.CRITICAL,
    6: SeverityLabel.CRITICAL,  # OCSF Fatal
}
_SEVERITY_ALIASES = {"FATAL": "CRITICAL", "INFO": "INFORMATIONAL"}
_STATUS_BY_ID = {
    0: "UNKNOWN",
    1: "NEW",
    2: "IN_PROGRESS",
    3: "SUPPRESSED",
    4: "RESOLVED",
    5: "ARCHIVED",
    6: "DELETED",
}
_STATUS_ALIASES = {"IN_PROCESS": "IN_PROGRESS"}


_SEVERITY_ORDER = (SeverityLabel.UNKNOWN, *_SEVERITY_BY_ID.values())


def _enum_id(value: object) -> int | None:
    """Accept an exact non-negative integer without rounding a fractional string."""
    if isinstance(value, str):
        return int(value) if re.fullmatch(r"[0-9]{1,3}", value) else None
    number = finite_number(value)
    return int(number) if number is not None and number.is_integer() else None


def _severity(finding: Mapping[str, Any]) -> tuple[SeverityLabel, float | None]:
    """Use the more severe of the ID and its caption, so a mismatch cannot hide a finding."""
    name = sanitize_text(finding.get("severity") or finding.get("severity_name"), max_length=32).upper()
    name = _SEVERITY_ALIASES.get(name, name)
    by_name = SeverityLabel(name) if name in SeverityLabel._value2member_map_ else SeverityLabel.UNKNOWN
    severity_id = _enum_id(finding.get("severity_id"))
    by_id = (
        _SEVERITY_BY_ID.get(severity_id, SeverityLabel.UNKNOWN)
        if severity_id is not None
        else SeverityLabel.UNKNOWN
    )
    return max(by_name, by_id, key=_SEVERITY_ORDER.index), bounded_score(finding.get("severity_id"))


def _status(finding: Mapping[str, Any]) -> str:
    """Return a canonical status; the OCSF ID is normative and the text is its caption."""
    status_id = _enum_id(finding.get("status_id"))
    if status_id in _STATUS_BY_ID:
        return _STATUS_BY_ID[status_id]
    text = sanitize_text(finding.get("status") or finding.get("status_code"), max_length=32)
    name = "_".join(text.upper().replace("-", " ").replace("_", " ").split())
    return _STATUS_ALIASES.get(name, name) or "NEW"


def adapt_ocsf(finding: Mapping[str, Any], *, event_time: object, event_region: object) -> NormalizedFinding:
    metadata = _mapping(finding.get("metadata"))
    finding_info = _mapping(finding.get("finding_info"))
    finding_id = sanitize_text(
        finding_info.get("uid") or finding.get("finding_uid") or metadata.get("uid"), max_length=512
    )
    title = sanitize_text(finding_info.get("title") or finding.get("message"), max_length=512)
    if not finding_id:
        raise FindingValidationError("ocsf_missing_finding_id")
    if not title:
        raise FindingValidationError("ocsf_missing_title")
    product = _mapping(metadata.get("product"))
    cloud = _mapping(finding.get("cloud"))
    account = _mapping(cloud.get("account"))
    resources = finding.get("resources")
    resource = (
        resources[0]
        if isinstance(resources, list) and resources and isinstance(resources[0], Mapping)
        else {}
    )
    severity, score = _severity(finding)
    status = _status(finding)
    created = _parse_time(
        finding_info.get("created_time_dt") or finding_info.get("created_time") or finding.get("time"),
        "ocsf_created_time",
    )
    updated = _parse_time(
        finding_info.get("modified_time_dt") or finding_info.get("modified_time") or finding.get("time"),
        "ocsf_updated_time",
    )
    parsed_event_time = _parse_time(event_time, "event_time")
    if parsed_event_time is None:
        raise FindingValidationError("missing_event_time")
    return NormalizedFinding(
        schema_family=SchemaFamily.OCSF,
        schema_version=sanitize_text(metadata.get("version"), max_length=32) or "1.6",
        finding_id=finding_id,
        source_product=sanitize_text(product.get("name") or metadata.get("product_name"), max_length=80)
        or "UNKNOWN",
        account_id=sanitize_text(account.get("uid"), max_length=64) or None,
        region=sanitize_text(cloud.get("region") or event_region, max_length=32) or None,
        title=title,
        description=sanitize_text(finding_info.get("desc") or finding.get("message"), max_length=4096)
        or None,
        severity_label=severity,
        severity_score=score,
        record_state=status if status in {"ARCHIVED", "DELETED"} else "ACTIVE",
        workflow_status=status,
        resource_type=sanitize_text(resource.get("type"), max_length=128) or None,
        resource_identifier=sanitize_resource_identifier(resource.get("uid")),
        created_at=created,
        updated_at=updated,
        event_time=parsed_event_time,
        is_sample=bool(finding.get("is_sample")),
        is_synthetic=bool(finding.get("is_synthetic")),
    )
