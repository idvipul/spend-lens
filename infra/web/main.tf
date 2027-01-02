# The public SpendLens web app on Azure Container Apps.
#
# Container Apps gives the app an https address with Azure's own certificate and sends
# plain http there too. It runs one small copy that stops when nobody uses it (scale to
# zero), so it costs close to nothing between visits; the first visit after a quiet spell
# takes a few seconds while it starts. Receipts and photos live on an Azure Files share,
# so they outlast restarts and new versions.

locals {
  name   = "spendlens-web"
  suffix = substr(md5(var.subscription_id), 0, 6)
  tags = {
    project    = "spendlens"
    component  = "web"
    managed_by = "terraform"
  }
}

resource "azurerm_resource_group" "web" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

# The app's logs, kept 30 days. The first 5 GB a month are free.
resource "azurerm_log_analytics_workspace" "web" {
  name                = "log-${local.name}"
  location            = azurerm_resource_group.web.location
  resource_group_name = azurerm_resource_group.web.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

# Where uploads, landed receipts, edits and the daily read log are kept.
resource "azurerm_storage_account" "web" {
  name                            = "stspendlensweb${local.suffix}"
  location                        = azurerm_resource_group.web.location
  resource_group_name             = azurerm_resource_group.web.name
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  allow_nested_items_to_be_public = false
  tags                            = local.tags
}

resource "azurerm_storage_share" "data" {
  name               = "spendlens-data"
  storage_account_id = azurerm_storage_account.web.id
  quota              = 5 # GB
}

resource "azurerm_container_app_environment" "web" {
  name                       = "cae-${local.name}"
  location                   = azurerm_resource_group.web.location
  resource_group_name        = azurerm_resource_group.web.name
  logs_destination           = "log-analytics"
  log_analytics_workspace_id = azurerm_log_analytics_workspace.web.id
  tags                       = local.tags
}

resource "azurerm_container_app_environment_storage" "data" {
  name                         = "spendlens-data"
  container_app_environment_id = azurerm_container_app_environment.web.id
  account_name                 = azurerm_storage_account.web.name
  share_name                   = azurerm_storage_share.data.name
  access_key                   = azurerm_storage_account.web.primary_access_key
  access_mode                  = "ReadWrite"
}

resource "azurerm_container_app" "web" {
  name                         = "ca-${local.name}"
  container_app_environment_id = azurerm_container_app_environment.web.id
  resource_group_name          = azurerm_resource_group.web.name
  revision_mode                = "Single"
  tags                         = local.tags

  secret {
    name  = "anthropic-api-key"
    value = var.anthropic_api_key
  }

  secret {
    name  = "access-keys"
    value = var.access_keys
  }

  secret {
    name  = "allowed-emails"
    value = var.allowed_emails
  }

  secret {
    name  = "session-secret"
    value = var.session_secret
  }

  secret {
    name  = "email-connection"
    value = azurerm_communication_service.web.primary_connection_string
  }

  ingress {
    external_enabled = true
    target_port      = 8000
    # false: a plain http visit is sent on to https.
    allow_insecure_connections = false

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  template {
    # One copy at most: the app keeps its files on one share, and one copy also caps cost.
    min_replicas = 0
    max_replicas = 1

    container {
      name    = "spendlens"
      image   = "${var.image}:${var.image_tag}"
      cpu     = 0.5
      memory  = "1Gi"
      command = ["spendlens", "serve"]

      env {
        name  = "SPENDLENS_HOST"
        value = "0.0.0.0"
      }
      env {
        name  = "PORT"
        value = "8000"
      }
      env {
        name  = "SPENDLENS_DATA_DIR"
        value = "/data"
      }
      env {
        name  = "SPENDLENS_DAILY_UPLOADS"
        value = tostring(var.daily_uploads)
      }
      env {
        name  = "SPENDLENS_DAILY_UPLOADS_TOTAL"
        value = tostring(var.daily_uploads_total)
      }
      env {
        name        = "ANTHROPIC_API_KEY"
        secret_name = "anthropic-api-key"
      }
      env {
        name        = "SPENDLENS_ACCESS_KEYS"
        secret_name = "access-keys"
      }
      env {
        name        = "SPENDLENS_ALLOWED_EMAILS"
        secret_name = "allowed-emails"
      }
      env {
        name        = "SPENDLENS_SESSION_SECRET"
        secret_name = "session-secret"
      }
      env {
        name  = "SPENDLENS_GOOGLE_CLIENT_ID"
        value = var.google_client_id
      }
      env {
        name  = "SPENDLENS_APPLE_BUNDLE_ID"
        value = var.apple_bundle_id
      }
      env {
        name        = "SPENDLENS_EMAIL_CONNECTION"
        secret_name = "email-connection"
      }
      env {
        name  = "SPENDLENS_EMAIL_SENDER"
        value = local.email_sender
      }
      env {
        name  = "SPENDLENS_ACCESS_CONTACT"
        value = var.access_contact
      }

      volume_mounts {
        name = "data"
        path = "/data"
      }

      liveness_probe {
        transport = "HTTP"
        port      = 8000
        path      = "/health"
      }
    }

    volume {
      name         = "data"
      storage_type = "AzureFile"
      storage_name = azurerm_container_app_environment_storage.data.name
      # The app runs as user 10001 (see the Dockerfile), so the share is mounted as that user.
      mount_options = "uid=10001,gid=10001,dir_mode=0750,file_mode=0640"
    }
  }
}

output "url" {
  description = "The public address of the web app."
  value       = "https://${azurerm_container_app.web.ingress[0].fqdn}"
}
