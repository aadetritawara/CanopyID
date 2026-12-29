terraform {
  required_version = ">= 1.15.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.44"
    }
  }
}

provider "aws" {
  region = var.region
  # Named explicitly so a different default login cannot be used by mistake.
  profile = var.aws_profile

  default_tags {
    tags = { Project = "canopyid" }
  }
}
