variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "us-east-1"
}

variable "app_name" {
  description = "Short application name used as a prefix for resource names"
  type        = string
  default     = "cigarlog"
}

variable "db_name" {
  description = "PostgreSQL database name"
  type        = string
  default     = "cigarlog_db"
}

variable "db_username" {
  description = "RDS master username"
  type        = string
  default     = "postgres"
}

variable "db_password" {
  description = "RDS master password"
  type        = string
  sensitive   = true
  # No default: must come from TF_VAR_db_password (see localENV.example).
  validation {
    condition     = length(var.db_password) >= 16 && !contains(["CHANGE_ME", "changeme", "password"], var.db_password)
    error_message = "db_password must be at least 16 characters and not a placeholder. Set TF_VAR_db_password."
  }
}

variable "app_db_password" {
  description = "Password for the API's least-privilege DB role (cigarlog_app); set by migrations"
  type        = string
  sensitive   = true
  validation {
    condition     = length(var.app_db_password) >= 16 && !contains(["CHANGE_ME", "changeme", "password"], var.app_db_password)
    error_message = "app_db_password must be at least 16 characters and not a placeholder. Set TF_VAR_app_db_password."
  }
}

variable "owner_db_password" {
  description = "Password for the schema-owner DB role (cigarlog_owner); used by migrations"
  type        = string
  sensitive   = true
  validation {
    condition     = length(var.owner_db_password) >= 16 && !contains(["CHANGE_ME", "changeme", "password"], var.owner_db_password)
    error_message = "owner_db_password must be at least 16 characters and not a placeholder. Set TF_VAR_owner_db_password."
  }
}

variable "secret_recovery_window_days" {
  description = "Secrets Manager recovery window; 0 deletes immediately (emulator/dev)"
  type        = number
  default     = 7
}

variable "notify_from_email" {
  description = "From address used by the notification service"
  type        = string
  default     = "noreply@cigarlog.local"
}

variable "cors_origins" {
  description = "Comma-separated list of allowed CORS origins"
  type        = string
  default     = "http://localhost:5173,http://localhost:3000"
}

variable "cognito_domain_prefix" {
  description = "Prefix for the Cognito hosted UI subdomain ({prefix}.auth.{region}.amazoncognito.com). Must be globally unique."
  type        = string
  default     = "auth"
}

variable "cognito_callback_urls" {
  description = "Allowed OAuth callback URLs for the SPA client"
  type        = list(string)
  default     = ["http://localhost:5173/callback"]
}

variable "cognito_logout_urls" {
  description = "Allowed logout redirect URLs for the SPA client"
  type        = list(string)
  default     = ["http://localhost:5173"]
}

variable "api_domain_name" {
  description = "Domain name clients use for the API, e.g. api.example.com. Use a dedicated subdomain: the API sends HSTS with includeSubDomains. Point its DNS record (CNAME or alias) at the alb_dns_name output."
  type        = string
  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]*[a-z0-9])?\\.)+[a-z]{2,}$", var.api_domain_name))
    error_message = "api_domain_name must be a bare domain name, without https:// or a path. Set TF_VAR_api_domain_name."
  }
}

variable "api_certificate_arn" {
  description = "ARN of an issued ACM certificate that covers api_domain_name, in aws_region"
  type        = string
  validation {
    condition     = can(regex("^arn:aws[a-z-]*:acm:[a-z0-9-]+:[0-9]{12}:certificate/", var.api_certificate_arn))
    error_message = "api_certificate_arn must be an ACM certificate ARN. Set TF_VAR_api_certificate_arn."
  }
}
