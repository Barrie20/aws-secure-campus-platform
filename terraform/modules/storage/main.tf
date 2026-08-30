variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

# S3 bucket where audit-service persists the immutable, append-only audit
# trail (in addition to Postgres) for long-term compliance retention.
resource "aws_kms_key" "storage" {
  description             = "KMS key for campus platform storage (audit logs, backups)"
  deletion_window_in_days = 7
  enable_key_rotation     = true
}

resource "aws_s3_bucket" "audit_logs" {
  bucket = "${var.project_name}-${var.environment}-audit-logs"

  tags = {
    Name        = "${var.project_name}-audit-logs"
    Environment = var.environment
  }
}

resource "aws_s3_bucket_versioning" "audit_logs" {
  bucket = aws_s3_bucket.audit_logs.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audit_logs" {
  bucket = aws_s3_bucket.audit_logs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.storage.arn
    }
  }
}

resource "aws_s3_bucket_public_access_block" "audit_logs" {
  bucket                  = aws_s3_bucket.audit_logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "audit_logs" {
  bucket = aws_s3_bucket.audit_logs.id

  rule {
    id     = "archive-and-expire"
    status = "Enabled"

    transition {
      days          = 90
      storage_class = "GLACIER"
    }

    expiration {
      days = 2555 # ~7 years, typical education-records compliance window
    }
  }
}

# Cross-region replicated backup bucket used by scripts/backup/automated-backup.sh
resource "aws_s3_bucket" "backups" {
  bucket = "${var.project_name}-${var.environment}-backups"

  tags = {
    Name        = "${var.project_name}-backups"
    Environment = var.environment
  }
}

resource "aws_s3_bucket_versioning" "backups" {
  bucket = aws_s3_bucket.backups.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "backups" {
  bucket = aws_s3_bucket.backups.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.storage.arn
    }
  }
}

resource "aws_s3_bucket_public_access_block" "backups" {
  bucket                  = aws_s3_bucket.backups.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# SNS topic used by payments-service to publish payment status events
resource "aws_sns_topic" "payment_notifications" {
  name              = "${var.project_name}-${var.environment}-payment-notifications"
  kms_master_key_id = "alias/aws/sns"
}

output "audit_bucket_arn" {
  value = aws_s3_bucket.audit_logs.arn
}

output "audit_bucket_name" {
  value = aws_s3_bucket.audit_logs.bucket
}

output "backups_bucket_name" {
  value = aws_s3_bucket.backups.bucket
}

output "payment_sns_topic_arn" {
  value = aws_sns_topic.payment_notifications.arn
}
