# terraform test: checks the plan without an AWS account. The fake AWS creates nothing.
mock_provider "aws" {
  mock_data "aws_ec2_instance_type_offerings" {
    defaults = {
      locations = ["ap-south-1b", "ap-south-1a"]
    }
  }
}

variables {
  revision = "0000000000000000000000000000000000000000"
}

run "the_server_is_safe_and_ends" {
  command = plan

  assert {
    condition     = aws_vpc_security_group_egress_rule.https.from_port == 443 && aws_vpc_security_group_egress_rule.https.to_port == 443
    error_message = "The server may talk to more than HTTPS."
  }
  assert {
    condition     = aws_instance.demo.instance_initiated_shutdown_behavior == "terminate"
    error_message = "A server that is only switched off still costs money."
  }
  assert {
    condition     = aws_instance.demo.root_block_device[0].delete_on_termination && aws_instance.demo.root_block_device[0].encrypted
    error_message = "The disk must be encrypted and deleted with the server."
  }
  assert {
    condition     = strcontains(aws_instance.demo.user_data, "OnBootSec=4h")
    error_message = "The server must delete itself after 4 hours."
  }
  assert {
    condition     = aws_instance.demo.metadata_options[0].http_tokens == "required" && aws_instance.demo.metadata_options[0].http_put_response_hop_limit == 1
    error_message = "A container could take over the rights of the server."
  }
}

run "refuses_an_expensive_server" {
  command = plan
  variables {
    instance_type = "p5.48xlarge"
  }
  expect_failures = [var.instance_type]
}

run "refuses_a_long_demo" {
  command = plan
  variables {
    hours = 100
  }
  expect_failures = [var.hours]
}

run "refuses_a_moving_version" {
  command = plan
  variables {
    revision = "main"
  }
  expect_failures = [var.revision]
}
