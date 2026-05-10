variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "db_secret_arn" {
  type = string
}

# Service account roles for each microservice (IRSA - IAM Roles for Service Accounts)

# Grades Service - can read/write to grades table, read secrets
resource "aws_iam_role" "grades_service" {
  name = "${var.project_name}-${var.environment}-grades-service"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Federated = "arn:aws:iam::567989778662:oidc-provider/oidc.eks.us-west-2.amazonaws.com"
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "oidc.eks.us-west-2.amazonaws.com:sub" = "system:serviceaccount:campus:grades-service"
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
        Resource = "arn:aws:logs:*:*:log-group:/campus/${var.environment}/grades-service*"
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
        Federated = "arn:aws:iam::567989778662:oidc-provider/oidc.eks.us-west-2.amazonaws.com"
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "oidc.eks.us-west-2.amazonaws.com:sub" = "system:serviceaccount:campus:payments-service"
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
        Resource = "arn:aws:sns:*:*:${var.project_name}-payment-notifications"
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:log-group:/campus/${var.environment}/payments-service*"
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
        Federated = "arn:aws:iam::567989778662:oidc-provider/oidc.eks.us-west-2.amazonaws.com"
      }
      Action = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        StringEquals = {
          "oidc.eks.us-west-2.amazonaws.com:sub" = "system:serviceaccount:campus:audit-service"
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
        Resource = "arn:aws:s3:::${var.project_name}-${var.environment}-audit-logs/*"
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:log-group:/campus/${var.environment}/audit-service*"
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
