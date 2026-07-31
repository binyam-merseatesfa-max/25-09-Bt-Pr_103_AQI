variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "eu-central-1"
}

variable "project_name" {
  description = "Short project name used as a resource prefix"
  type        = string
  default     = "bt-aqi"
}

variable "app_tag" {
  description = "Value of the Version tag applied to all resources"
  type        = string
  default     = "v1.1"
}

variable "github_deploy_role_name" {
  description = "Name of the IAM role GitHub Actions assumes via OIDC — created manually in AWS console (see docs/SETUP_AWS_RESOURCES.md) so the first deploy can succeed"
  type        = string
  default     = "bt-aqi-github-deploy"
}

variable "ecr_repository_name" {
  description = "Name of the ECR repository for the Lambda container image — created manually in AWS console (see docs/SETUP_AWS_RESOURCES.md)"
  type        = string
  default     = "bt-aqi-lambda"
}
