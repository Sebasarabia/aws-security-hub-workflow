# SPDX-License-Identifier: MIT-0
locals {
  name = "${var.project_name}-${var.environment}"
  # Also the Powertools metric dimension, so deployments never share a failure metric.
  processor_name = "${local.name}-processor"
  alarm_actions  = setunion(var.alarm_action_arns, aws_sns_topic.alarms[*].arn)
  common_tags = merge(var.additional_tags, {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "Terraform"
    Purpose     = "EducationalReference"
  })

  event_patterns = {
    for family, pattern in {
      ocsf = {
        source        = ["aws.securityhub"]
        "detail-type" = ["Findings Imported V2"]
      }
      asff = {
        source        = ["aws.securityhub"]
        "detail-type" = ["Security Hub Findings - Imported"]
      }
    } : family => pattern if var.finding_schema_mode == family || var.finding_schema_mode == "dual"
  }
}
