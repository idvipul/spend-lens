# Inputs. Real values go in terraform.tfvars, which Git ignores; see terraform.tfvars.example.

variable "subscription_id" {
  description = "The Azure subscription to build in (az account show --query id -o tsv)."
  type        = string
}

variable "project" {
  description = "Short project name, used in every resource name."
  type        = string
  default     = "spendlens"
}

variable "environment" {
  description = "Environment name, like dev or prod."
  type        = string
  default     = "dev"
}

variable "location" {
  description = "Azure region. Central India keeps the data in India."
  type        = string
  default     = "centralindia"
}

variable "databricks_sku" {
  description = "trial gives 14 days of free Premium DBUs (Pay-As-You-Go subscriptions only); premium is the paid tier."
  type        = string
  default     = "trial"

  validation {
    condition     = contains(["trial", "premium"], var.databricks_sku)
    error_message = "Use trial or premium. Unity Catalog needs Premium features, which trial includes."
  }
}

variable "monthly_budget" {
  description = "Monthly spend, in your billing currency, that the budget alert watches."
  type        = number
  default     = 3000
}

variable "budget_start" {
  description = "First day of the first budget month, in RFC 3339 (must be the 1st of a month)."
  type        = string
  default     = "2026-12-01T00:00:00Z"
}

variable "allowed_ips" {
  description = "Public IPv4 addresses let through the firewalls, like your home IP (curl -4 -s https://ifconfig.me)."
  type        = list(string)

  validation {
    condition     = length(var.allowed_ips) > 0 && alltrue([for ip in var.allowed_ips : can(regex("^\\d{1,3}(\\.\\d{1,3}){3}$", ip))])
    error_message = "Give at least one plain IPv4 address, like 203.0.113.10, or Terraform itself is locked out."
  }
}

variable "owner_object_id" {
  description = "Your own Entra ID object id (az ad signed-in-user show --query id -o tsv); gets your Key Vault and storage roles."
  type        = string
}

variable "ci_client_id" {
  description = "Client id of the GitHub Actions identity (printed by make bootstrap). Empty: no CI."
  type        = string
  default     = ""
}

variable "ci_object_id" {
  description = "Object id of the GitHub Actions identity (printed by make bootstrap)."
  type        = string
  default     = ""
}

variable "ci_ips" {
  description = "Extra IPv4 addresses for Key Vault's firewall; the deploy workflow sets its runner's."
  type        = list(string)
  default     = []
}

variable "azure_databricks_object_id" {
  description = "Object id of Microsoft's AzureDatabricks app in your directory (printed by make bootstrap)."
  type        = string
}

variable "databricks_auth_type" {
  description = "How Terraform signs in to Databricks: azure-cli on your Mac, github-oidc-azure in CI."
  type        = string
  default     = "azure-cli"
}

variable "alert_email" {
  description = "Where budget alerts are sent."
  type        = string
}
