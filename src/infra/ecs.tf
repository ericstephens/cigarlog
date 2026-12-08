resource "aws_cloudwatch_log_group" "api" {
  name              = "/ecs/${var.app_name}-api"
  retention_in_days = 7

  tags = {
    Name = "${var.app_name}-api"
  }
}

resource "aws_ecs_cluster" "main" {
  name = "${var.app_name}-cluster"

  tags = {
    Name = "${var.app_name}-cluster"
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.app_name}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "512"
  memory                   = "1024"
  execution_role_arn       = aws_iam_role.ecs_exec.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name  = "api"
      image = "${aws_ecr_repository.api.repository_url}:latest"

      portMappings = [
        {
          containerPort = 8000
          protocol      = "tcp"
        }
      ]

      environment = [
        {
          name  = "OIDC_ISSUER"
          value = local.cognito_issuer
        },
        {
          # Cognito access tokens carry client_id (not aud); the API checks it
          # against JWT_AUDIENCE.
          name  = "JWT_AUDIENCE"
          value = aws_cognito_user_pool_client.spa.id
        },
        {
          # Registration goes through Cognito; disable the Keycloak admin proxy.
          name  = "KEYCLOAK_ADMIN_URL"
          value = ""
        },
        {
          # The API parses CORS_ORIGINS as a JSON list.
          name  = "CORS_ORIGINS"
          value = jsonencode([for o in split(",", var.cors_origins) : trimspace(o)])
        },
        {
          name  = "NOTIFY_BACKEND"
          value = "ses"
        },
        {
          name  = "NOTIFY_FROM_EMAIL"
          value = var.notify_from_email
        },
        {
          name  = "AWS_DEFAULT_REGION"
          value = var.aws_region
        }
      ]

      secrets = [
        {
          name      = "DATABASE_URL"
          valueFrom = aws_secretsmanager_secret.app_database_url.arn
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.api.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])

  tags = {
    Name = "${var.app_name}-api"
  }
}

# One-off migration task (no service). Run before deploying a new API version:
#   aws ecs run-task --cluster <cluster> --task-definition <app>-migrate \
#     --launch-type FARGATE --network-configuration '...'
resource "aws_ecs_task_definition" "migrate" {
  family                   = "${var.app_name}-migrate"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "256"
  memory                   = "512"
  execution_role_arn       = aws_iam_role.ecs_exec.arn

  container_definitions = jsonencode([
    {
      name      = "migrate"
      image     = "${aws_ecr_repository.migrate.repository_url}:latest"
      essential = true

      secrets = [
        {
          name      = "DATABASE_URL"
          valueFrom = aws_secretsmanager_secret.migrate_database_url.arn
        },
        {
          name      = "CIGARLOG_APP_DB_PASSWORD"
          valueFrom = aws_secretsmanager_secret.app_db_password.arn
        }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.api.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "migrate"
        }
      }
    }
  ])

  tags = {
    Name = "${var.app_name}-migrate"
  }
}

resource "aws_ecs_service" "api" {
  name            = "${var.app_name}-api"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = [aws_subnet.public_1.id, aws_subnet.public_2.id]
    security_groups  = [aws_security_group.api_sg.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }

  depends_on = [aws_lb_listener.http]

  tags = {
    Name = "${var.app_name}-api"
  }
}
