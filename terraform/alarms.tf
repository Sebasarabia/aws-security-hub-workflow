# SPDX-License-Identifier: MIT-0
# CloudWatch cannot publish to the escalation topic: the AWS managed alias/aws/sns key
# policy does not allow it and cannot be edited. Operations alerts also have a different
# audience from security escalations, so they get their own topic and key.
data "aws_caller_identity" "current" {
  count = var.create_alarm_topic ? 1 : 0
}

data "aws_partition" "current" {
  count = var.create_alarm_topic ? 1 : 0
}

locals {
  alarm_account   = one(data.aws_caller_identity.current[*].account_id)
  alarm_partition = one(data.aws_partition.current[*].partition)
  alarm_names = [
    for suffix in [
      "lambda-errors",
      "lambda-throttles",
      "dlq-visible",
      "notification-failures",
      "processing-failures-visible",
      "failure-destination-errors",
    ] : "${local.name}-${suffix}"
  ]
}

resource "aws_kms_key" "alarms" {
  count                   = var.create_alarm_topic ? 1 : 0
  description             = "Encrypts ${local.name} operations alerts sent by CloudWatch alarms"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "AccountAdministration"
        Effect    = "Allow"
        Principal = { AWS = "arn:${local.alarm_partition}:iam::${local.alarm_account}:root" }
        Action    = "kms:*"
        Resource  = "*"
      },
      {
        Sid       = "AllowCloudWatchAlarms"
        Effect    = "Allow"
        Principal = { Service = "cloudwatch.amazonaws.com" }
        Action    = ["kms:Decrypt", "kms:GenerateDataKey"]
        Resource  = "*"
        # SNS always supplies this context. The topic policy restricts the calling alarm.
        Condition = {
          StringEquals = {
            "kms:EncryptionContext:aws:sns:topicArn" = "arn:${local.alarm_partition}:sns:${var.aws_region}:${local.alarm_account}:${local.name}-alarms"
          }
        }
      }
    ]
  })
}

resource "aws_kms_alias" "alarms" {
  count         = var.create_alarm_topic ? 1 : 0
  name          = "alias/${local.name}-alarms"
  target_key_id = aws_kms_key.alarms[0].key_id
}

resource "aws_sns_topic" "alarms" {
  count             = var.create_alarm_topic ? 1 : 0
  name              = "${local.name}-alarms"
  kms_master_key_id = aws_kms_key.alarms[0].arn
}

resource "aws_sns_topic_policy" "alarms" {
  count = var.create_alarm_topic ? 1 : 0
  arn   = aws_sns_topic.alarms[0].arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AllowThisStacksAlarms"
      Effect    = "Allow"
      Principal = { Service = "cloudwatch.amazonaws.com" }
      Action    = "sns:Publish"
      Resource  = aws_sns_topic.alarms[0].arn
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.alarm_account }
        ArnEquals = {
          "aws:SourceArn" = [
            for name in local.alarm_names :
            "arn:${local.alarm_partition}:cloudwatch:${var.aws_region}:${local.alarm_account}:alarm:${name}"
          ]
        }
      }
    }]
  })
}
