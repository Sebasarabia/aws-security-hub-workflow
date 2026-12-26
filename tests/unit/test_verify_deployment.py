# SPDX-License-Identifier: MIT-0
"""The read-only verifier must accept supported deployments and reject drift."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]
_SPEC = importlib.util.spec_from_file_location("verify_deployment", ROOT / "scripts/verify_deployment.py")
assert _SPEC is not None and _SPEC.loader is not None
verify = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(verify)

NAME = "security-hub-workflow-demo"
ARN = "arn:aws:{}:us-east-1:000000000000:{}"
TOPIC = ARN.format("sns", f"{NAME}-escalation")
FUNCTION = ARN.format("lambda", f"function:{NAME}-processor")
DLQ, FAILURES = "https://sqs.example/dlq", "https://sqs.example/failures"
DETAIL = {"ocsf": "Findings Imported V2", "asff": "Security Hub Findings - Imported"}


def rule_arn(family: str) -> str:
    return ARN.format("events", f"rule/{NAME}-{family}-findings")


class FakeAWS:
    """One object standing in for every client; attributes model a healthy stack."""

    def __init__(self, mode: str = "ocsf") -> None:
        self.families = ["ocsf", "asff"] if mode == "dual" else [mode]
        self.mode = mode
        self.rule_state = "ENABLED"
        self.failure_destination = "arn:failures"
        self.alarm_actions: list[str] = [TOPIC]
        self.actions_enabled = True
        self.target_extra: dict[str, Any] = {}
        self.retries = 2
        self.dlq_effect = "Allow"
        self.destination_metric = "DestinationDeliveryFailures"
        self.role_actions = ["sqs:SendMessage"]
        self.detail = dict(DETAIL)
        self.invoke_sources = [rule_arn(family) for family in self.families]

    def client(self, service: str) -> FakeAWS:
        del service
        return self

    def get_function_configuration(self, **_: Any) -> dict[str, Any]:
        return {
            "State": "Active",
            "Runtime": "python3.13",
            "Architectures": ["arm64"],
            "Timeout": 30,
            "FunctionArn": FUNCTION,
            "Role": f"arn:aws:iam::000000000000:role/{NAME}-processor",
            "CodeSha256": "not-the-package",
            "Environment": {
                "Variables": {
                    "FINDING_SCHEMA_MODE": self.mode,
                    "IDEMPOTENCY_TABLE": f"{NAME}-idempotency",
                    "NOTIFICATION_TOPIC_ARN": TOPIC,
                    "IDEMPOTENCY_EXPIRY_SECONDS": "86400",
                    "POWERTOOLS_LOG_LEVEL": "INFO",
                    "POWERTOOLS_METRICS_NAMESPACE": "SecurityHubWorkflow",
                    "POWERTOOLS_SERVICE_NAME": f"{NAME}-processor",
                    "TRIAGE_POLICY_PATH": "config/triage-policy.json",
                }
            },
        }

    def describe_table(self, **_: Any) -> dict[str, Any]:
        return {
            "Table": {
                "TableStatus": "ACTIVE",
                "BillingModeSummary": {"BillingMode": "PAY_PER_REQUEST"},
                "SSEDescription": {"Status": "ENABLED"},
            }
        }

    def describe_time_to_live(self, **_: Any) -> dict[str, Any]:
        return {"TimeToLiveDescription": {"AttributeName": "expiration", "TimeToLiveStatus": "ENABLED"}}

    def describe_continuous_backups(self, **_: Any) -> dict[str, Any]:
        recovery = {"PointInTimeRecoveryStatus": "DISABLED"}
        return {"ContinuousBackupsDescription": {"PointInTimeRecoveryDescription": recovery}}

    def get_topic_attributes(self, **_: Any) -> dict[str, Any]:
        return {"Attributes": {"KmsMasterKeyId": "alias/aws/sns", "SubscriptionsConfirmed": "0"}}

    def describe_rule(self, **kwargs: Any) -> dict[str, Any]:
        family = "asff" if "asff" in kwargs["Name"] else "ocsf"
        pattern = {"source": ["aws.securityhub"], "detail-type": [self.detail[family]]}
        return {"State": self.rule_state, "Arn": rule_arn(family), "EventPattern": json.dumps(pattern)}

    def list_targets_by_rule(self, **_: Any) -> dict[str, Any]:
        retry = {"MaximumEventAgeInSeconds": 3600, "MaximumRetryAttempts": 10}
        return {
            "Targets": [
                {
                    "Arn": FUNCTION,
                    "RetryPolicy": retry,
                    "DeadLetterConfig": {"Arn": "arn:dlq"},
                    **self.target_extra,
                }
            ]
        }

    def get_queue_attributes(self, **kwargs: Any) -> dict[str, Any]:
        policy = {
            "Statement": [
                {
                    "Effect": self.dlq_effect,
                    "Resource": "arn:dlq",
                    "Principal": {"Service": "events.amazonaws.com"},
                    "Action": "sqs:SendMessage",
                    "Condition": {"ArnEquals": {"aws:SourceArn": [rule_arn(f) for f in self.families]}},
                }
            ]
        }
        return {
            "Attributes": {
                "SqsManagedSseEnabled": "true",
                "ApproximateNumberOfMessages": "0",
                "QueueArn": "arn:dlq" if kwargs["QueueUrl"] == DLQ else "arn:failures",
                "Policy": json.dumps(policy),
            }
        }

    def get_function_event_invoke_config(self, **_: Any) -> dict[str, Any]:
        return {
            "DestinationConfig": {"OnFailure": {"Destination": self.failure_destination}},
            "MaximumRetryAttempts": self.retries,
            "MaximumEventAgeInSeconds": 21600,
        }

    def get_policy(self, **_: Any) -> dict[str, Any]:
        invoke = [
            {
                "Effect": "Allow",
                "Principal": {"Service": "events.amazonaws.com"},
                "Action": "lambda:InvokeFunction",
                "Condition": {"ArnLike": {"AWS:SourceArn": source}},
            }
            for source in self.invoke_sources
        ]
        return {"Policy": json.dumps({"Statement": invoke})}

    def get_role_policy(self, **_: Any) -> dict[str, Any]:
        return {
            "PolicyDocument": {
                "Statement": [{"Effect": "Allow", "Action": self.role_actions, "Resource": "arn:failures"}]
            }
        }

    def describe_log_groups(self, **kwargs: Any) -> dict[str, Any]:
        return {"logGroups": [{"logGroupName": kwargs["logGroupNamePrefix"], "retentionInDays": 30}]}

    def describe_alarms(self, **kwargs: Any) -> dict[str, Any]:
        function = {"FunctionName": f"{NAME}-processor"}
        visible = "ApproximateNumberOfMessagesVisible"
        metrics = {
            "lambda-errors": ("AWS/Lambda", "Errors", function),
            "lambda-throttles": ("AWS/Lambda", "Throttles", function),
            "failure-destination-errors": ("AWS/Lambda", self.destination_metric, function),
            "dlq-visible": ("AWS/SQS", visible, {"QueueName": "dlq"}),
            "processing-failures-visible": ("AWS/SQS", visible, {"QueueName": "failures"}),
            "notification-failures": (
                "SecurityHubWorkflow",
                "NotificationFailures",
                {"service": f"{NAME}-processor"},
            ),
        }
        return {
            "MetricAlarms": [
                {
                    "AlarmName": kwargs["AlarmNamePrefix"] + suffix,
                    "AlarmActions": self.alarm_actions,
                    "ActionsEnabled": self.actions_enabled,
                    "Namespace": namespace,
                    "MetricName": name,
                    "Dimensions": [{"Name": key, "Value": value} for key, value in dimensions.items()],
                }
                for suffix, (namespace, name, dimensions) in metrics.items()
            ]
        }


def run(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    aws: FakeAWS,
    *extra: str,
    family: str = "ocsf",
) -> dict[str, str]:
    monkeypatch.setattr(verify.boto3, "Session", lambda **_: aws)
    arguments = {
        "--function-name": f"{NAME}-processor",
        "--table-name": f"{NAME}-idempotency",
        "--topic-arn": TOPIC,
        "--rule-name": f"{NAME}-{family}-findings",
        "--dlq-url": DLQ,
        "--failure-queue-url": FAILURES,
        "--schema-mode": aws.mode,
    }
    flat = [part for pair in arguments.items() for part in pair]
    monkeypatch.setattr("sys.argv", ["verify_deployment.py", *flat, *extra])
    assert verify.main() == 0
    result: dict[str, str] = json.loads(capsys.readouterr().out)
    return result


@pytest.mark.parametrize(
    ("mode", "family"), [("ocsf", "ocsf"), ("asff", "asff"), ("dual", "ocsf"), ("dual", "asff")]
)
def test_supported_modes_pass(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], mode: str, family: str
) -> None:
    report = run(monkeypatch, capsys, FakeAWS(mode), family=family)
    assert report["eventbridge"] == "enabled_single_restricted_target"
    assert report["alarms"] == "present_with_actions"


def test_report_does_not_claim_unperformed_checks(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    aws = FakeAWS()
    aws.alarm_actions = []
    report = run(monkeypatch, capsys, aws)
    assert report["lambda"].endswith("package_not_checked")
    assert report["alarms"] == "present_without_actions"

    package = tmp_path / "package.zip"
    package.write_bytes(b"different")
    with pytest.raises(RuntimeError, match="checksum does not match"):
        run(monkeypatch, capsys, aws, "--package", str(package))


def test_disabled_workflow_requires_the_flag(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    aws = FakeAWS()
    with pytest.raises(RuntimeError, match="not disabled"):
        run(monkeypatch, capsys, aws, "--workflow-disabled")
    aws.rule_state = "DISABLED"
    assert run(monkeypatch, capsys, aws, "--workflow-disabled")["eventbridge"].startswith("disabled")
    with pytest.raises(RuntimeError, match="not enabled"):
        run(monkeypatch, capsys, aws)


def test_drift_is_rejected(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    aws = FakeAWS()
    aws.failure_destination = "arn:other"
    with pytest.raises(RuntimeError, match="not retained"):
        run(monkeypatch, capsys, aws)

    aws = FakeAWS("dual")
    aws.invoke_sources = [rule_arn("asff"), rule_arn("asff")]
    with pytest.raises(RuntimeError, match="does not cover the rule"):
        run(monkeypatch, capsys, aws)


@pytest.mark.parametrize(
    ("attribute", "value", "message"),
    [
        ("detail", {"ocsf": DETAIL["ocsf"], "asff": DETAIL["ocsf"]}, "event pattern"),
        ("target_extra", {"Input": "{}"}, "rewrites the event"),
        ("retries", 0, "retry count"),
        ("role_actions", ["sns:Publish"], "cannot write"),
        ("dlq_effect", "Deny", "does not allow delivery"),
        ("destination_metric", "Errors", "wrong metric"),
    ],
)
def test_silent_loss_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    attribute: str,
    value: object,
    message: str,
) -> None:
    aws = FakeAWS("dual")
    setattr(aws, attribute, value)
    with pytest.raises(RuntimeError, match=message):
        run(monkeypatch, capsys, aws, family="asff")


def test_paused_alarms_are_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    aws = FakeAWS()
    aws.actions_enabled = False
    assert run(monkeypatch, capsys, aws)["alarms"] == "present_without_actions"
