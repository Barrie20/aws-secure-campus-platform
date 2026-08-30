provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "campus-platform"
      Environment = var.environment
      ManagedBy   = "terraform"
      Owner       = var.owner
    }
  }
}

variable "aws_region" {
  type    = string
  default = "us-west-2"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "owner" {
  description = "Tag identifying who owns this environment"
  type        = string
  default     = "platform-team"
}

variable "alert_email" {
  description = "Email address that receives CloudWatch/SNS alerts"
  type        = string
  default     = "" # set via terraform.tfvars or -var, never commit real addresses
}

locals {
  project_name = "campus-platform"
  environment  = var.environment
}

module "vpc" {
  source       = "../../modules/vpc"
  project_name = local.project_name
  environment  = local.environment
  vpc_cidr     = "10.0.0.0/16"
}

module "eks" {
  source             = "../../modules/eks"
  project_name       = local.project_name
  environment        = local.environment
  vpc_id             = module.vpc.vpc_id
  private_subnet_ids = module.vpc.private_subnet_ids
  kubernetes_version = "1.29"
}

module "rds" {
  source              = "../../modules/rds"
  project_name        = local.project_name
  environment         = local.environment
  vpc_id              = module.vpc.vpc_id
  database_subnet_ids = module.vpc.database_subnet_ids
}

module "waf" {
  source       = "../../modules/waf"
  project_name = local.project_name
  environment  = local.environment
}

module "ecr" {
  source       = "../../modules/ecr"
  project_name = local.project_name
  environment  = local.environment
}

module "storage" {
  source       = "../../modules/storage"
  project_name = local.project_name
  environment  = local.environment
}

module "iam" {
  source                = "../../modules/iam"
  project_name          = local.project_name
  environment           = local.environment
  db_secret_arn         = module.rds.db_secret_arn
  oidc_provider_arn     = module.eks.oidc_provider_arn
  oidc_provider_url     = module.eks.oidc_provider_url
  audit_bucket_arn      = module.storage.audit_bucket_arn
  payment_sns_topic_arn = module.storage.payment_sns_topic_arn
}

module "monitoring" {
  source            = "../../modules/monitoring"
  project_name      = local.project_name
  environment       = local.environment
  eks_cluster_name  = module.eks.cluster_name
  alert_email       = var.alert_email
}

output "eks_cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "eks_cluster_name" {
  value = module.eks.cluster_name
}

output "rds_endpoint" {
  value     = module.rds.db_endpoint
  sensitive = true
}

output "ecr_repository_urls" {
  value = module.ecr.repository_urls
}

output "audit_bucket_name" {
  value = module.storage.audit_bucket_name
}

output "sns_alerts_topic_arn" {
  value = module.monitoring.sns_topic_arn
}

output "waf_web_acl_arn" {
  value = module.waf.web_acl_arn
}
