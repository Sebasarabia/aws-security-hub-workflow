# SPDX-License-Identifier: MIT-0
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000000" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/mock", id = "mock-role" }
  }
  mock_resource "aws_cloudwatch_log_group" {
    defaults = { arn = "arn:aws:logs:us-east-1:000000000000:log-group:mock" }
  }
  mock_resource "aws_dynamodb_table" {
    defaults = { arn = "arn:aws:dynamodb:us-east-1:000000000000:table/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:000000000000:mock" }
  }
  mock_resource "aws_sqs_queue" {
    defaults = {
      arn = "arn:aws:sqs:us-east-1:000000000000:mock"
      id  = "https://sqs.us-east-1.amazonaws.com/000000000000/mock"
      url = "https://sqs.us-east-1.amazonaws.com/000000000000/mock"
    }
  }
  mock_resource "aws_lambda_function" {
    defaults = { arn = "arn:aws:lambda:us-east-1:000000000000:function:mock" }
  }
  mock_resource "aws_cloudwatch_event_rule" {
    defaults = { arn = "arn:aws:events:us-east-1:000000000000:rule/mock" }
  }
}

variables {
  # Mocked provider tests only require a deterministic local file for source_code_hash.
  lambda_package_path = "../config/triage-policy.json"
  # Pin these so an ignored local *.auto.tfvars file cannot change the results.
  finding_schema_mode = "ocsf"
  workflow_enabled    = true
  create_alarm_topic  = false
  environment         = "demo"
}

run "default_ocsf_configuration" {
  command = apply

  assert {
    condition     = var.finding_schema_mode == "ocsf"
    error_message = "OCSF must be the default schema mode."
  }
  assert {
    condition     = length(aws_cloudwatch_event_rule.findings) == 1 && contains(keys(aws_cloudwatch_event_rule.findings), "ocsf")
    error_message = "Default routing must create only the OCSF rule."
  }
  assert {
    condition     = jsondecode(aws_cloudwatch_event_rule.findings["ocsf"].event_pattern)["detail-type"][0] == "Findings Imported V2"
    error_message = "OCSF detail type is incorrect."
  }
  assert {
    condition     = aws_lambda_function.processor.runtime == "python3.13" && aws_lambda_function.processor.architectures[0] == "arm64"
    error_message = "Lambda runtime or architecture changed."
  }
  assert {
    condition     = aws_lambda_function.processor.timeout == 30
    error_message = "Lambda timeout default changed."
  }
  assert {
    condition     = aws_lambda_function.processor.environment[0].variables["FINDING_SCHEMA_MODE"] == "ocsf"
    error_message = "Lambda schema environment is incorrect."
  }
  assert {
    condition = (
      aws_lambda_function.processor.environment[0].variables["POWERTOOLS_LOG_LEVEL"] == "INFO" &&
      !contains(keys(aws_lambda_function.processor.environment[0].variables), "LOG_LEVEL")
    )
    error_message = "Lambda must use the supported Powertools log-level environment variable."
  }
  assert {
    condition     = aws_cloudwatch_event_target.processor["ocsf"].dead_letter_config[0].arn == aws_sqs_queue.eventbridge_dlq.arn
    error_message = "EventBridge target must use the DLQ."
  }
  assert {
    condition = (
      aws_cloudwatch_event_target.processor["ocsf"].retry_policy[0].maximum_event_age_in_seconds == 3600 &&
      aws_cloudwatch_event_target.processor["ocsf"].retry_policy[0].maximum_retry_attempts == 10
    )
    error_message = "EventBridge retry policy changed unexpectedly."
  }
  assert {
    condition = (
      aws_lambda_permission.eventbridge["ocsf"].principal == "events.amazonaws.com" &&
      aws_lambda_permission.eventbridge["ocsf"].action == "lambda:InvokeFunction" &&
      aws_lambda_permission.eventbridge["ocsf"].source_arn == aws_cloudwatch_event_rule.findings["ocsf"].arn
    )
    error_message = "Lambda invocation permission must be scoped to the intended EventBridge rule."
  }
  assert {
    condition = (
      aws_dynamodb_table.idempotency.billing_mode == "PAY_PER_REQUEST" &&
      aws_dynamodb_table.idempotency.ttl[0].enabled &&
      aws_dynamodb_table.idempotency.ttl[0].attribute_name == "expiration" &&
      aws_dynamodb_table.idempotency.server_side_encryption[0].enabled &&
      !aws_dynamodb_table.idempotency.point_in_time_recovery[0].enabled
    )
    error_message = "DynamoDB must use on-demand billing, TTL, encryption, and no default PITR."
  }
  assert {
    condition     = aws_sns_topic.escalation.kms_master_key_id == "alias/aws/sns"
    error_message = "SNS must use encryption by default."
  }
  assert {
    condition     = aws_cloudwatch_log_group.processor.retention_in_days == 30
    error_message = "Log retention default changed."
  }
  assert {
    condition = (
      jsondecode(aws_sqs_queue_policy.eventbridge_dlq.policy).Statement[0].Principal.Service == "events.amazonaws.com" &&
      jsondecode(aws_sqs_queue_policy.eventbridge_dlq.policy).Statement[0].Action == "sqs:SendMessage" &&
      jsondecode(aws_sqs_queue_policy.eventbridge_dlq.policy).Statement[0].Resource == aws_sqs_queue.eventbridge_dlq.arn &&
      jsondecode(aws_sqs_queue_policy.eventbridge_dlq.policy).Statement[0].Condition.ArnEquals["aws:SourceArn"] != null
    )
    error_message = "DLQ policy must grant only the intended EventBridge rules."
  }
  assert {
    condition = (
      length(jsondecode(aws_iam_role_policy.processor.policy).Statement) == 4 &&
      alltrue([for statement in jsondecode(aws_iam_role_policy.processor.policy).Statement : statement.Resource != "*"]) &&
      alltrue(flatten([
        for statement in jsondecode(aws_iam_role_policy.processor.policy).Statement : [
          for action in flatten([statement.Action]) : !endswith(action, "*")
        ]
      ]))
    )
    error_message = "Lambda role must not contain wildcard actions or wildcard resources."
  }
  assert {
    condition = (
      toset(jsondecode(aws_iam_role_policy.processor.policy).Statement[0].Action) == toset(["logs:CreateLogStream", "logs:PutLogEvents"]) &&
      toset(jsondecode(aws_iam_role_policy.processor.policy).Statement[1].Action) == toset(["dynamodb:DeleteItem", "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]) &&
      jsondecode(aws_iam_role_policy.processor.policy).Statement[2].Action == "sns:Publish" &&
      jsondecode(aws_iam_role_policy.processor.policy).Statement[3].Action == "sqs:SendMessage"
    )
    error_message = "Lambda IAM actions changed outside the reviewed least-privilege set."
  }
  assert {
    condition = (
      aws_cloudwatch_metric_alarm.lambda_errors.metric_name == "Errors" &&
      aws_cloudwatch_metric_alarm.lambda_throttles.metric_name == "Throttles" &&
      aws_cloudwatch_metric_alarm.dlq_visible.metric_name == "ApproximateNumberOfMessagesVisible" &&
      aws_cloudwatch_metric_alarm.notification_failures.dimensions["service"] == "security-hub-workflow-demo-processor" &&
      aws_lambda_function.processor.environment[0].variables["POWERTOOLS_SERVICE_NAME"] == aws_cloudwatch_metric_alarm.notification_failures.dimensions["service"]
    )
    error_message = "Required alarms or the Powertools service dimension are missing."
  }
  assert {
    condition     = local.common_tags["Project"] == var.project_name && local.common_tags["ManagedBy"] == "Terraform"
    error_message = "Required default tags are missing."
  }
}

run "failed_events_are_retained" {
  command = apply
  assert {
    condition = (
      aws_lambda_function_event_invoke_config.processor.destination_config[0].on_failure[0].destination == aws_sqs_queue.processing_failures.arn &&
      aws_lambda_function_event_invoke_config.processor.maximum_retry_attempts == 2 &&
      aws_sqs_queue.processing_failures.sqs_managed_sse_enabled &&
      aws_cloudwatch_metric_alarm.processing_failures_visible.dimensions["QueueName"] == aws_sqs_queue.processing_failures.name
    )
    error_message = "Findings that exhaust Lambda retries must be retained, encrypted, and alarmed."
  }
}

run "alarms_notify_configured_target" {
  command = apply
  variables { alarm_action_arns = ["arn:aws:sns:us-east-1:000000000000:ops-alerts"] }
  assert {
    condition = alltrue([
      for alarm in [
        aws_cloudwatch_metric_alarm.lambda_errors,
        aws_cloudwatch_metric_alarm.lambda_throttles,
        aws_cloudwatch_metric_alarm.dlq_visible,
        aws_cloudwatch_metric_alarm.notification_failures,
        aws_cloudwatch_metric_alarm.processing_failures_visible,
        aws_cloudwatch_metric_alarm.failure_destination_errors,
      ] : alarm.alarm_actions == var.alarm_action_arns
    ])
    error_message = "Every alarm must notify the configured target."
  }
}

run "managed_alarm_topic" {
  command = apply
  variables { create_alarm_topic = true }
  assert {
    condition = (
      aws_sns_topic.alarms[0].kms_master_key_id == aws_kms_key.alarms[0].arn &&
      aws_kms_key.alarms[0].enable_key_rotation &&
      contains(aws_cloudwatch_metric_alarm.lambda_errors.alarm_actions, aws_sns_topic.alarms[0].arn)
    )
    error_message = "Alarms must use the managed topic, encrypted with a rotating key."
  }
  assert {
    condition = (
      jsondecode(aws_kms_key.alarms[0].policy).Statement[1].Principal.Service == "cloudwatch.amazonaws.com" &&
      jsondecode(aws_kms_key.alarms[0].policy).Statement[1].Condition.StringEquals["kms:EncryptionContext:aws:sns:topicArn"] == "arn:aws:sns:us-east-1:000000000000:security-hub-workflow-demo-alarms"
    )
    error_message = "CloudWatch may use the key only for the alarm topic."
  }
  assert {
    condition = (
      jsondecode(aws_sns_topic_policy.alarms[0].policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "000000000000" &&
      toset(jsondecode(aws_sns_topic_policy.alarms[0].policy).Statement[0].Condition.ArnEquals["aws:SourceArn"]) == toset([
        for alarm in [
          aws_cloudwatch_metric_alarm.lambda_errors,
          aws_cloudwatch_metric_alarm.lambda_throttles,
          aws_cloudwatch_metric_alarm.dlq_visible,
          aws_cloudwatch_metric_alarm.notification_failures,
          aws_cloudwatch_metric_alarm.processing_failures_visible,
          aws_cloudwatch_metric_alarm.failure_destination_errors,
        ] : "arn:aws:cloudwatch:us-east-1:000000000000:alarm:${alarm.alarm_name}"
      ])
    )
    error_message = "Exactly this stack's alarms may publish to the alarm topic."
  }
}

run "alarm_topic_is_optional" {
  command = apply
  assert {
    condition     = length(aws_kms_key.alarms) == 0 && length(aws_sns_topic.alarms) == 0
    error_message = "A billable key must not be created unless requested."
  }
}

run "invalid_alarm_action" {
  command = plan
  variables { alarm_action_arns = ["ops@example.com"] }
  expect_failures = [var.alarm_action_arns]
}

run "environments_have_separate_metrics" {
  command = apply
  variables { environment = "staging" }
  assert {
    condition     = aws_cloudwatch_metric_alarm.notification_failures.dimensions["service"] == "security-hub-workflow-staging-processor"
    error_message = "Each environment must use its own failure metric."
  }
}

run "invalid_environment" {
  command = plan
  variables { environment = "Not Valid" }
  expect_failures = [var.environment]
}

run "asff_compatibility" {
  command = apply
  variables { finding_schema_mode = "asff" }
  assert {
    condition     = length(aws_cloudwatch_event_rule.findings) == 1 && jsondecode(aws_cloudwatch_event_rule.findings["asff"].event_pattern)["detail-type"][0] == "Security Hub Findings - Imported"
    error_message = "ASFF compatibility routing is incorrect."
  }
}

run "dual_teaching_mode" {
  command = apply
  variables { finding_schema_mode = "dual" }
  assert {
    condition     = length(aws_cloudwatch_event_rule.findings) == 2
    error_message = "Dual mode must create separate OCSF and ASFF rules."
  }
}

run "suspended_workflow" {
  command = apply
  variables { workflow_enabled = false }
  assert {
    condition     = alltrue([for rule in aws_cloudwatch_event_rule.findings : rule.state == "DISABLED"])
    error_message = "Suspended workflows must retain disabled EventBridge rules."
  }
}

run "invalid_schema_mode" {
  command = plan
  variables { finding_schema_mode = "invalid" }
  expect_failures = [var.finding_schema_mode]
}

run "invalid_log_level" {
  command = plan
  variables { log_level = "TRACE" }
  expect_failures = [var.log_level]
}

run "existing_sns_kms_key" {
  command = apply
  variables {
    sns_kms_key_arn = "arn:aws:kms:us-east-1:000000000000:key/00000000-0000-0000-0000-000000000000"
  }

  assert {
    condition     = aws_sns_topic.escalation.kms_master_key_id == var.sns_kms_key_arn
    error_message = "SNS must use the supplied KMS key."
  }
  assert {
    condition = (
      length(jsondecode(aws_iam_role_policy.processor.policy).Statement) == 5 &&
      jsondecode(aws_iam_role_policy.processor.policy).Statement[4].Sid == "UseExistingSnsKey" &&
      toset(jsondecode(aws_iam_role_policy.processor.policy).Statement[4].Action) == toset(["kms:Decrypt", "kms:GenerateDataKey", "kms:GenerateDataKeyWithoutPlaintext"]) &&
      jsondecode(aws_iam_role_policy.processor.policy).Statement[4].Resource == var.sns_kms_key_arn
    )
    error_message = "Lambda must receive only the required permissions on the supplied SNS KMS key."
  }
}

run "required_tags_cannot_be_overridden" {
  command = apply
  variables {
    additional_tags = {
      ManagedBy = "SomeoneElse"
      Owner     = "security-team"
    }
  }

  assert {
    condition = (
      local.common_tags["ManagedBy"] == "Terraform" &&
      local.common_tags["Owner"] == "security-team"
    )
    error_message = "Additional tags must not replace required ownership tags."
  }
}
