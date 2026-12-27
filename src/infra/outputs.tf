output "rds_host" {
  description = "RDS instance hostname"
  value       = aws_db_instance.postgres.address
}

output "rds_port" {
  description = "RDS instance port"
  value       = aws_db_instance.postgres.port
}

output "rds_endpoint" {
  description = "RDS instance endpoint (host:port)"
  value       = aws_db_instance.postgres.endpoint
}

output "database_url" {
  # The AWS emulator provides RDS API emulation only — it does not expose a
  # real PostgreSQL wire endpoint. Actual connections use the postgres:16
  # sidecar container on 127.0.0.1:5433 (managed by manage.sh emulator:start).
  description = "Connection URL for the main database (postgres sidecar)"
  value       = "postgresql+psycopg2://${var.db_username}:${var.db_password}@127.0.0.1:5433/${var.db_name}"
  sensitive   = true
}

output "test_database_url" {
  description = "Connection URL for the test database (postgres sidecar)"
  value       = "postgresql+psycopg2://${var.db_username}:${var.db_password}@127.0.0.1:5433/${var.db_name}_test"
  sensitive   = true
}

output "ecr_repository_url" {
  description = "ECR repository URL for the API image"
  value       = aws_ecr_repository.api.repository_url
}

output "migrate_ecr_repository_url" {
  description = "ECR repository URL for the migration image (built from src/db)"
  value       = aws_ecr_repository.migrate.repository_url
}

output "migrate_task_definition" {
  description = "Task definition family to run migrations (aws ecs run-task)"
  value       = aws_ecs_task_definition.migrate.family
}

output "ecs_cluster_name" {
  description = "ECS cluster that runs the API and the migrate task"
  value       = aws_ecs_cluster.main.name
}

output "migrate_network_configuration" {
  description = "Network configuration for the migrate task (aws ecs run-task)"
  value = jsonencode({
    awsvpcConfiguration = {
      subnets        = [aws_subnet.public_1.id, aws_subnet.public_2.id]
      securityGroups = [aws_security_group.migrate_sg.id]
      # No NAT gateway: the task needs a public IP to pull its image.
      assignPublicIp = "ENABLED"
    }
  })
}

output "alb_dns_name" {
  description = "ALB DNS name; point the api_domain_name DNS record here"
  value       = aws_lb.main.dns_name
}

output "api_url" {
  description = "Base URL for the API"
  value       = "https://${var.api_domain_name}"
}

output "cognito_user_pool_id" {
  description = "Cognito User Pool ID"
  value       = aws_cognito_user_pool.main.id
}

output "cognito_client_id" {
  description = "Cognito SPA app client ID"
  value       = aws_cognito_user_pool_client.spa.id
}

output "cognito_issuer" {
  description = "OIDC issuer URL — use as OIDC_ISSUER (API) and VITE_OIDC_AUTHORITY (UI)"
  value       = local.cognito_issuer
}

output "cognito_hosted_ui" {
  description = "Cognito hosted sign-in UI base URL"
  value       = "https://${aws_cognito_user_pool_domain.main.domain}.auth.${var.aws_region}.amazoncognito.com"
}
