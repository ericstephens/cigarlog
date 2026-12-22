# ── Secrets (AWS Secrets Manager) ─────────────────────────────────────────────
#
# Database credentials are injected into ECS tasks via `secrets` (fetched by
# the task execution role at start), never as plaintext `environment` values.
#
#   api task       -> DATABASE_URL as cigarlog_app (no superuser, RLS applies)
#   migrate task   -> DATABASE_URL as cigarlog_owner (schema owner, NOLOGIN)
#                     CIGARLOG_APP_DB_PASSWORD (sets cigarlog_app's password)
#                     CIGARLOG_OWNER_DB_PASSWORD (sets cigarlog_owner's password)

locals {
  db_endpoint = aws_db_instance.postgres.endpoint

  app_database_url = "postgresql+asyncpg://cigarlog_app:${urlencode(var.app_db_password)}@${local.db_endpoint}/${var.db_name}"

  # Migration runs as cigarlog_owner (schema owner), not RDS master
  migrate_database_url = "postgresql+psycopg2://${urlencode(var.owner_db_password)}@${local.db_endpoint}/${var.db_name}"
}

resource "aws_secretsmanager_secret" "app_database_url" {
  name                    = "${var.app_name}/api/database-url"
  description             = "API DATABASE_URL (cigarlog_app role)"
  recovery_window_in_days = var.secret_recovery_window_days
}

resource "aws_secretsmanager_secret_version" "app_database_url" {
  secret_id     = aws_secretsmanager_secret.app_database_url.id
  secret_string = local.app_database_url
}

resource "aws_secretsmanager_secret" "migrate_database_url" {
  name                    = "${var.app_name}/migrate/database-url"
  description             = "Migration DATABASE_URL (schema owner)"
  recovery_window_in_days = var.secret_recovery_window_days
}

resource "aws_secretsmanager_secret_version" "migrate_database_url" {
  secret_id     = aws_secretsmanager_secret.migrate_database_url.id
  secret_string = local.migrate_database_url
}

resource "aws_secretsmanager_secret" "app_db_password" {
  name                    = "${var.app_name}/migrate/app-db-password"
  description             = "Password migrations set on the cigarlog_app role"
  recovery_window_in_days = var.secret_recovery_window_days
}

resource "aws_secretsmanager_secret_version" "app_db_password" {
  secret_id     = aws_secretsmanager_secret.app_db_password.id
  secret_string = var.app_db_password
}

resource "aws_secretsmanager_secret" "owner_db_password" {
  name                    = "${var.app_name}/migrate/owner-db-password"
  description             = "Password for cigarlog_owner schema-owner role"
  recovery_window_in_days = var.secret_recovery_window_days
}

resource "aws_secretsmanager_secret_version" "owner_db_password" {
  secret_id     = aws_secretsmanager_secret.owner_db_password.id
  secret_string = var.owner_db_password
}
