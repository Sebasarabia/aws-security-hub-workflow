# Troubleshooting

- `SCHEMA_MODE_REJECTED`: event family differs from configured mode; inspect the two
  exact detail types and use `dual` only deliberately.
- `event_must_contain_exactly_one_finding`: the documented contract was not met; do not
  weaken validation. Capture only sanitized structural diagnostics.
- EventBridge DLQ message: delivery to Lambda failed. Inspect message attributes such as
  rule/target ARN and error code, repair permission/target issues, then replay manually.
- Lambda `Errors`/`ProcessingErrors`: invocation arrived but application/downstream work
  failed. After two retries the event moves to the processing-failures queue.
- Processing-failures message: `requestPayload` holds the original event, which is a real
  finding, so handle it as sensitive. Fix the cause, invoke the processor with only that
  payload, confirm the decision, then delete the message. Messages expire after 14 days.
- `failure-destination-errors` alarm: Lambda could not save a failed event, for example
  because of queue permissions or message size. Check the source finding in Security Hub.
- Alarm fired but nobody was notified: set `create_alarm_topic` or `alarm_action_arns` and
  confirm a subscription. An existing target topic must allow
  CloudWatch to publish, and must not use `alias/aws/sns` encryption; use a customer
  managed key that grants CloudWatch access, or a topic without KMS encryption.
- No SNS delivery: confirm decision is `ESCALATE`, then inspect topic subscriptions,
  endpoint confirmation, topic/key policy, and `NotificationFailures` without copying
  raw findings.
- Duplicates: exact updates are suppressed within TTL; changed `updated_at`, workflow
  status, or triage decision is intentionally a new key. Dual mode can create semantic duplicates.
- Terraform account guard: replace the placeholder with the intended 12-digit account;
  never remove the guard merely to make deployment proceed.

