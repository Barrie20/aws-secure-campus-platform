variable "project_name" {
  type = string
}

variable "environment" {
  type = string
}

variable "services" {
  description = "List of microservice names that need an ECR repository"
  type        = list(string)
  default     = ["grades-service", "payments-service", "auth-service", "audit-service"]
}

# One scanned, encrypted, lifecycle-managed repo per microservice.
# Keeping this in Terraform (instead of clicking repos into existence)
# means `terraform apply` is the single source of truth for the registry.
resource "aws_ecr_repository" "service" {
  for_each = toset(var.services)

  name                 = "${var.project_name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = aws_kms_key.ecr.arn
  }

  tags = {
    Name    = "${var.project_name}-${each.key}"
    Service = each.key
  }
}

resource "aws_kms_key" "ecr" {
  description             = "KMS key for ECR image encryption - ${var.project_name}"
  deletion_window_in_days = 7
  enable_key_rotation     = true
}

# Keep only the last 15 tagged images and expire untagged images after 7 days
resource "aws_ecr_lifecycle_policy" "service" {
  for_each   = aws_ecr_repository.service
  repository = each.value.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Expire untagged images after 7 days"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 7
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep last 15 tagged images"
        selection = {
          tagStatus     = "tagged"
          tagPrefixList = ["v", "sha", "latest"]
          countType     = "imageCountMoreThan"
          countNumber   = 15
        }
        action = { type = "expire" }
      }
    ]
  })
}

output "repository_urls" {
  value = { for k, v in aws_ecr_repository.service : k => v.repository_url }
}
