variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "db_secret_arn" {
  type = string
}

variable "oidc_provider_arn" {
  description = "ARN of the EKS cluster's IAM OIDC provider (from the eks module)"
  type        = string
}

variable "oidc_provider_url" {
  description = "URL of the EKS cluster's IAM OIDC provider, without the https:// prefix (from the eks module)"
  type        = string
}

variable "audit_bucket_arn" {
  description = "ARN of the S3 bucket used for audit log storage"
  type        = string
}

variable "payment_sns_topic_arn" {
  description = "ARN of the SNS topic used for payment notifications"
  type        = string
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

# Service account roles for each microservice (IRSA - IAM Roles for Service Accounts)
# Uses the cluster's own OIDC provider (module.eks output) instead of a hardcoded
# account ID / region so this works in any AWS account or region unmodified.

# Grades Service - can read/write to grades table, read secrets
resource "aws_iam_role" "grades_service" {
  name = "${var.project_name}-${var.environment}-grades-service"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Federated = var.oidc_provider_arn
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${var.oidc_provider_url}:sub" = "system:serviceaccount:campus:grades-service"
          "${var.oidc_provider_url}:aud" = "sts.amazonaws.com"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "grades_service" {
  name = "grades-service-policy"
  role = aws_iam_role.grades_service.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue"
        ]
        Resource = [var.db_secret_arn]
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/campus/${var.environment}/grades-service*"
      }
    ]
  })
}

# Payments Service - more restricted, can only access payment-related secrets
resource "aws_iam_role" "payments_service" {
  name = "${var.project_name}-${var.environment}-payments-service"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Federated = var.oidc_provider_arn
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${var.oidc_provider_url}:sub" = "system:serviceaccount:campus:payments-service"
          "${var.oidc_provider_url}:aud" = "sts.amazonaws.com"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "payments_service" {
  name = "payments-service-policy"
  role = aws_iam_role.payments_service.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue"
        ]
        Resource = [var.db_secret_arn]
      },
      {
        Effect = "Allow"
        Action = [
          "sns:Publish"
        ]
        Resource = var.payment_sns_topic_arn
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/campus/${var.environment}/payments-service*"
      }
    ]
  })
}

# Audit Service - read-only access to CloudTrail, write to S3 audit bucket
resource "aws_iam_role" "audit_service" {
  name = "${var.project_name}-${var.environment}-audit-service"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Federated = var.oidc_provider_arn
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "${var.oidc_provider_url}:sub" = "system:serviceaccount:campus:audit-service"
          "${var.oidc_provider_url}:aud" = "sts.amazonaws.com"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "audit_service" {
  name = "audit-service-policy"
  role = aws_iam_role.audit_service.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject"
        ]
        Resource = "${var.audit_bucket_arn}/*"
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:log-group:/campus/${var.environment}/audit-service*"
      }
    ]
  })
}

output "grades_service_role_arn" {
  value = aws_iam_role.grades_service.arn
}

output "payments_service_role_arn" {
  value = aws_iam_role.payments_service.arn
}

output "audit_service_role_arn" {
  value = aws_iam_role.audit_service.arn
}
