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

variable "alert_email" {
  description = "Where budget alerts are sent."
  type        = string
}
