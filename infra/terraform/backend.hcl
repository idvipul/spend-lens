# Where Terraform keeps its state. Written by infra/bootstrap/bootstrap.sh.
resource_group_name  = "rg-spendlens-tfstate"
storage_account_name = "stspendlenstfstate984a92"
container_name       = "tfstate"
key                  = "spendlens-dev.tfstate"
use_azuread_auth     = true
