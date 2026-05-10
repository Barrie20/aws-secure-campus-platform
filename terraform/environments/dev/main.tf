provider "aws" {
  region = "us-west-2"

  default_tags {
    tags = {
      Project     = "campus-platform"
      Environment = "dev"
      ManagedBy   = "terraform"
      Owner       = "alpha-barrie"
    }
  }
}

locals {
  project_name = "campus-platform"
  environment  = "dev"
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

module "iam" {
  source        = "../../modules/iam"
  project_name  = local.project_name
  environment   = local.environment
  db_secret_arn = module.rds.db_secret_arn
}

output "eks_cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "rds_endpoint" {
  value     = module.rds.db_endpoint
  sensitive = true
}
