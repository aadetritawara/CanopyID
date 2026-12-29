# ==========================================
# Network
# ==========================================

resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"
  tags       = { Name = "canopyid" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "canopyid" }
}

resource "aws_subnet" "public" {
  vpc_id     = aws_vpc.main.id
  cidr_block = "10.0.1.0/24"
  tags       = { Name = "canopyid-public" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "canopyid-public" }

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# No inbound rules: the server is reached only through an SSM tunnel, which it
# opens itself from the inside.
resource "aws_security_group" "server" {
  name        = "canopyid-server"
  description = "CanopyID server: outbound web traffic only"
  vpc_id      = aws_vpc.main.id
}

# HTTPS for SSM, Docker images, Groq and Wikipedia. HTTP for system packages.
# These services have no fixed addresses to limit the rule to.
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "web" {
  for_each = { http = 80, https = 443 }

  security_group_id = aws_security_group.server.id
  description       = "Outbound ${each.key}"
  ip_protocol       = "tcp"
  from_port         = each.value
  to_port           = each.value
  cidr_ipv4         = "0.0.0.0/0"
}

# ==========================================
# Release bucket
# ==========================================

# Holds the source archive the server builds from, because the repo is private.
# S3's default encryption is enough here; a customer-managed key adds a fee.
#trivy:ignore:AWS-0132
resource "aws_s3_bucket" "releases" {
  bucket_prefix = "canopyid-releases-"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "releases" {
  bucket                  = aws_s3_bucket.releases.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ==========================================
# Server permissions
# ==========================================

resource "aws_iam_role" "server" {
  name = "canopyid-server"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

# Lets SSM manage the server. It also allows reading Parameter Store, where the
# .env.prod secrets are kept.
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "read_releases" {
  name = "read-releases"
  role = aws_iam_role.server.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "s3:GetObject"
      Resource = "${aws_s3_bucket.releases.arn}/*"
    }]
  })
}

resource "aws_iam_instance_profile" "server" {
  name = "canopyid-server"
  role = aws_iam_role.server.name
}

# ==========================================
# Server
# ==========================================

# Ubuntu packages Docker Compose and includes the SSM agent.
data "aws_ssm_parameter" "ubuntu_ami" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

resource "aws_instance" "server" {
  ami                    = nonsensitive(data.aws_ssm_parameter.ubuntu_ami.value)
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.server.id]
  iam_instance_profile   = aws_iam_instance_profile.server.name
  user_data              = file("${path.module}/setup_server.sh")

  # Needed for outbound traffic. Nothing can connect in without an inbound rule.
  associate_public_ip_address = true

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1 # containers cannot use the server's permissions
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  tags = { Name = "canopyid-server" }

  # Setup downloads packages, so the network must be ready first.
  depends_on = [
    aws_route_table_association.public,
    aws_vpc_security_group_egress_rule.web,
  ]

  lifecycle {
    # The database lives on this server: a newer Ubuntu image must not replace it.
    ignore_changes = [ami]
  }
}
