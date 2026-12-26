# SPDX-License-Identifier: MIT-0
output "lambda_function_name" {
  description = "Finding processor Lambda function name."
  value       = aws_lambda_function.processor.function_name
}

output "sns_topic_arn" {
  description = "Escalation SNS topic ARN; subscriptions are intentionally not created."
  value       = aws_sns_topic.escalation.arn
}

output "alarm_topic_arn" {
  description = "Operations alarm SNS topic ARN, or null when create_alarm_topic is false."
  value       = one(aws_sns_topic.alarms[*].arn)
}

output "idempotency_table_name" {
  description = "Ephemeral Powertools idempotency table name."
  value       = aws_dynamodb_table.idempotency.name
}

output "eventbridge_rule_arns" {
  description = "EventBridge finding rule ARNs by schema family."
  value       = { for family, rule in aws_cloudwatch_event_rule.findings : family => rule.arn }
}

output "eventbridge_dlq_url" {
  description = "SQS URL for failed EventBridge target deliveries."
  value       = aws_sqs_queue.eventbridge_dlq.url
}

output "processing_failures_queue_url" {
  description = "SQS URL for findings that exhausted their Lambda retries."
  value       = aws_sqs_queue.processing_failures.url
}
