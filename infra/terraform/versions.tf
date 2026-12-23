# Which Terraform and which provider versions this project is written for.
# The exact provider builds are pinned in .terraform.lock.hcl, which is committed.
terraform {
  required_version = ">= 1.9"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.16"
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
    resource_group {
      # Lets terraform destroy remove the group even if Azure added things to it.
      prevent_deletion_if_contains_resources = false
    }
  }
}
