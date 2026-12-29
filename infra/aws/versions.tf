terraform {
  required_version = ">= 1.17.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

# The keys for AWS never stand here. Terraform uses the sign-in of the AWS program "aws".
provider "aws" {
  region = var.region

  default_tags {
    tags = { project = "ai-build-fixer" }
  }
}
