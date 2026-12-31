# The web app's own Terraform, apart from the data platform in infra/terraform, so that
# `make tf-destroy` there never touches the public app, and this one can come and go alone.
terraform {
  required_version = ">= 1.9"

  # Same state storage as the data platform, under its own key (backend.hcl).
  backend "azurerm" {}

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
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}
