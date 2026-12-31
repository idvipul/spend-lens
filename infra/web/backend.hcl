# Where the web app's Terraform keeps its state: the same storage as the data platform,
# under its own key, so the two never touch each other's state.
resource_group_name  = "rg-spendlens-tfstate"
storage_account_name = "stspendlenstfstate984a92"
container_name       = "tfstate"
key                  = "spendlens-web.tfstate"
use_azuread_auth     = true
