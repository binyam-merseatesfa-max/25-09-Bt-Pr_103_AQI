terraform {
  required_version = ">= 1.10.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Backend for remote state. Requires the S3 bucket to exist first — create
  # it manually in the AWS console (see docs/SETUP_AWS_RESOURCES.md). Then run:
  # terraform init -migrate-state
  backend "s3" {
    bucket         = "bt-aqi-tfstate"
    key            = "terraform.tfstate"
    region         = "eu-central-1"
    encrypt        = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.aws_region
}
