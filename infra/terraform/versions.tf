# Which Terraform and which provider versions this project is written for.
# The exact provider builds are pinned in .terraform.lock.hcl, which is committed.
terraform {
  required_version = ">= 1.9"

  # State lives in Azure storage, so your Mac and GitHub Actions share it and Azure locks
  # it during a run. Where exactly is in backend.hcl (make bootstrap writes it).
  backend "azurerm" {}

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
    }
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.149"
    }
  }
}

provider "azurerm" {
  subscription_id = var.subscription_id

  features {
    key_vault {
      # A dev vault is deleted for good on destroy, so the name can be reused.
      purge_soft_delete_on_destroy = true
    }
    storage {
      # Terraform manages storage only through Azure Resource Manager, never the storage
      # firewall's data side, so a closed firewall never blocks a plan.
      data_plane_available = false
    }
    resource_group {
      # Lets terraform destroy remove the group even if Azure added things to it.
      prevent_deletion_if_contains_resources = false
    }
  }
}

# Talks to the Databricks workspace (Unity Catalog, secret scopes). On your Mac it signs in
# with az login; in GitHub Actions with GitHub's token (ARM_CLIENT_ID and ARM_TENANT_ID).
provider "databricks" {
  host                        = "https://${azurerm_databricks_workspace.main.workspace_url}"
  azure_workspace_resource_id = azurerm_databricks_workspace.main.id
  auth_type                   = var.databricks_auth_type
}
