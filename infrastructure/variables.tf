variable "region" {
  description = "The project's assigned AWS Region. Resources cannot be created in any other."
  type        = string
  default     = "us-east-2"
}

variable "aws_profile" {
  description = "The AWS CLI profile to deploy with"
  type        = string
  default     = "aws-project"
}

variable "instance_type" {
  description = "An x86 EC2 instance type with at least 2 GB of memory"
  type        = string
  default     = "t3.small"
}
