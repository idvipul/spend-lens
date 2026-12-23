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

variable "alert_email" {
  description = "Where budget alerts are sent."
  type        = string
}
