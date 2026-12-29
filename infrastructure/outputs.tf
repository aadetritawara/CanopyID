output "instance_id" {
  description = "The server's ID, used for SSM commands"
  value       = aws_instance.server.id
}

output "release_bucket" {
  description = "Where to upload the source archive"
  value       = aws_s3_bucket.releases.bucket
}

output "tunnel_command" {
  description = "Opens the app at http://localhost:9090 while it runs"
  value = join(" ", [
    "aws ssm start-session",
    "--profile ${var.aws_profile}",
    "--region ${var.region}",
    "--target ${aws_instance.server.id}",
    "--document-name AWS-StartPortForwardingSession",
    "--parameters portNumber=80,localPortNumber=9090",
  ])
}
