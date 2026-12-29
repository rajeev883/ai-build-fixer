output "enter" {
  description = "Opens a terminal on the server."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.demo.id}"
}

output "deletes_itself_after_hours" {
  value = var.hours
}
