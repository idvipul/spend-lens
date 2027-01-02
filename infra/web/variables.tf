# Inputs. Real values go in infra/web/terraform.tfvars, which Git ignores; see
# terraform.tfvars.example. The two secrets end up in the Terraform state, which sits in
# private Azure storage that only you can read.

variable "subscription_id" {
  description = "The Azure subscription (az account show --query id -o tsv)."
  type        = string
}

variable "location" {
  description = "Azure region. Central India keeps the data in India."
  type        = string
  default     = "centralindia"
}

variable "image" {
  description = "The app's container image, built and pushed by the Web image workflow."
  type        = string
  default     = "ghcr.io/idvipul/spend-lens"
}

variable "image_tag" {
  description = "Which build to run: the short commit id the Web image workflow tagged it with."
  type        = string
}

variable "anthropic_api_key" {
  description = "The Claude API key that reads receipts."
  type        = string
  sensitive   = true
}

variable "access_keys" {
  description = "Who may use the app, as user:key pairs, like vipul:k1,demo:k2."
  type        = string
  sensitive   = true
}

variable "daily_uploads" {
  description = "New receipts one person may send per day."
  type        = number
  default     = 20
}

variable "daily_uploads_total" {
  description = "New receipts everyone together may send per day: a ceiling on the Claude bill."
  type        = number
  default     = 20
}

variable "alert_email" {
  description = "Where Azure emails the web app's budget alerts."
  type        = string
}

variable "monthly_budget" {
  description = "Monthly spend on the web app's resource group, in your billing currency, that the alert watches."
  type        = number
  default     = 500
}

variable "budget_start" {
  description = "First day of the first budget month, in RFC 3339 (must be the 1st of a month)."
  type        = string
  default     = "2027-01-01T00:00:00Z"
}

variable "allowed_emails" {
  description = "Who may sign in, as email=user pairs, like me@gmail.com=vipul,friend@example.com."
  type        = string
  sensitive   = true
}

variable "session_secret" {
  description = "Signs sign-in sessions: a long random value (python3 -c \"import secrets; print(secrets.token_urlsafe(32))\")."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.session_secret) >= 32
    error_message = "Use at least 32 characters."
  }
}

variable "google_client_id" {
  description = "The Google Cloud OAuth client id for Sign in with Google; empty leaves the button off."
  type        = string
  default     = ""
}

variable "apple_bundle_id" {
  description = "The iPhone app's bundle ID for Sign in with Apple; empty leaves Apple sign-in off."
  type        = string
  default     = ""
}

variable "access_contact" {
  description = "The owner's email, where requests to join are sent; never shown on the page. Empty turns asking to join off."
  type        = string
  default     = ""
}
