# SPDX-License-Identifier: MIT-0
resource "aws_cloudwatch_log_group" "processor" {
  name              = "/aws/lambda/${local.processor_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "processor" {
  function_name    = local.processor_name
  description      = "Validates, normalizes, and triages Security Hub findings without remediation"
  role             = aws_iam_role.processor.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "finding_processor.handler.lambda_handler"
  filename         = var.lambda_package_path
  source_code_hash = filebase64sha256(var.lambda_package_path)
  timeout          = var.lambda_timeout_seconds
  memory_size      = 256

  environment {
    variables = {
      FINDING_SCHEMA_MODE          = var.finding_schema_mode
      IDEMPOTENCY_TABLE            = aws_dynamodb_table.idempotency.name
      IDEMPOTENCY_EXPIRY_SECONDS   = tostring(var.idempotency_expiry_seconds)
      NOTIFICATION_TOPIC_ARN       = aws_sns_topic.escalation.arn
      TRIAGE_POLICY_PATH           = "config/triage-policy.json"
      POWERTOOLS_SERVICE_NAME      = local.processor_name
      POWERTOOLS_METRICS_NAMESPACE = "SecurityHubWorkflow"
      POWERTOOLS_LOG_LEVEL         = var.log_level
    }
  }

  tracing_config {
    mode = "PassThrough"
  }

  depends_on = [aws_cloudwatch_log_group.processor]
}

# EventBridge's DLQ covers delivery only. Without this destination, an event that Lambda
# accepted but could not process is discarded after its retries.
resource "aws_sqs_queue" "processing_failures" {
  name                      = "${local.name}-processing-failures"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_lambda_function_event_invoke_config" "processor" {
  function_name                = aws_lambda_function.processor.function_name
  maximum_event_age_in_seconds = 21600
  maximum_retry_attempts       = 2

  destination_config {
    on_failure {
      destination = aws_sqs_queue.processing_failures.arn
    }
  }

  # Lambda validates that the role can already write to the destination.
  depends_on = [aws_iam_role_policy.processor]
}
