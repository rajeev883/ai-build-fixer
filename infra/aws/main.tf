# One small server for a short demo. Nobody can connect to it from outside, not even we:
# we enter through AWS Systems Manager, to which the server connects by itself.

# --- Network: a small one of its own, so nothing else in the account is touched ---

resource "aws_vpc" "demo" {
  cidr_block = "10.20.0.0/24"
}

# Not every data center has every size of server.
data "aws_ec2_instance_type_offerings" "places" {
  location_type = "availability-zone"

  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
}

resource "aws_subnet" "demo" {
  vpc_id            = aws_vpc.demo.id
  cidr_block        = "10.20.0.0/26"
  availability_zone = sort(data.aws_ec2_instance_type_offerings.places.locations)[0]
}

resource "aws_internet_gateway" "demo" {
  vpc_id = aws_vpc.demo.id
}

resource "aws_route_table" "demo" {
  vpc_id = aws_vpc.demo.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.demo.id
  }
}

resource "aws_route_table_association" "demo" {
  subnet_id      = aws_subnet.demo.id
  route_table_id = aws_route_table.demo.id
}

resource "aws_security_group" "demo" {
  name_prefix = "build-fixer-"
  description = "Nothing comes in. Only HTTPS goes out."
  vpc_id      = aws_vpc.demo.id
}

# There is no rule for incoming traffic, so AWS refuses all of it.
#
# Trivy warns that HTTPS may go to every address. We accept it: a rule can name addresses but
# not "github.com", and the addresses of GitHub, Groq and the others change all the time.
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.demo.id
  description       = "GitHub, Groq, smee.io, AWS and downloads"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

# --- Rights: the server may only talk to Systems Manager ---

resource "aws_iam_role" "demo" {
  name_prefix = "build-fixer-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

# Made by AWS. It also lets the server read our two secrets from the Parameter Store.
resource "aws_iam_role_policy_attachment" "systems_manager" {
  role       = aws_iam_role.demo.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "demo" {
  name_prefix = "build-fixer-"
  role        = aws_iam_role.demo.name
}

# --- Server ---

# The newest Amazon Linux 2023. AWS keeps its ID under this name.
data "aws_ssm_parameter" "amazon_linux" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_instance" "demo" {
  ami                    = data.aws_ssm_parameter.amazon_linux.insecure_value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.demo.id
  vpc_security_group_ids = [aws_security_group.demo.id]
  iam_instance_profile   = aws_iam_instance_profile.demo.name

  # Needed to reach the internet. The other way, a NAT gateway, costs more than the server.
  associate_public_ip_address = true

  # Switching off means deleting, together with the disk. So a forgotten server stops costing.
  instance_initiated_shutdown_behavior = "terminate"

  user_data_replace_on_change = true
  user_data = templatefile("${path.module}/setup.sh.tftpl", {
    hours    = var.hours
    region   = var.region
    revision = var.revision
  })

  # The rights of the server can be asked for only with a token, and only from the server
  # itself: one hop means that a container, such as our sandbox, gets no answer.
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true
    delete_on_termination = true
  }

  tags = { Name = "ai-build-fixer-demo" }

  # The server downloads its programs at the first start, so the way out must exist before.
  depends_on = [
    aws_route_table_association.demo,
    aws_vpc_security_group_egress_rule.https,
    aws_iam_role_policy_attachment.systems_manager,
  ]
}
