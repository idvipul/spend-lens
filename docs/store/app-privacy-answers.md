# App Privacy answers in App Store Connect

SpendLens doesn't track anyone and shows no ads.

| Data type (Apple's name) | Collected? | Linked to the person | Used for tracking | Purpose |
|---|---|---|---|---|
| Contact Info > Email Address | Yes | Yes | No | App Functionality (signing in) |
| Financial Info > Other Financial Info | Yes | Yes | No | App Functionality (the receipts' totals and the budget) |
| Purchases > Purchase History | Yes | Yes | No | App Functionality (what each receipt shows was bought) |
| User Content > Photos or Videos | Yes | Yes | No | App Functionality (the receipt photos the person sends) |
| Identifiers > User ID | Yes | Yes | No | App Functionality (whose receipts these are) |
| Diagnostics, Location, Contacts, Browsing | No | | | |

- **Who processes it:** Microsoft Azure in Central India stores it and sends sign-in emails. Anthropic's Claude API reads each receipt photo.
- **Deleting it:** Delete my account, in the app and on the web, removes every receipt, photo and the budget.
- **Camera:** used only when the person taps Take a photo, with `NSCameraUsageDescription` set.
- **Encryption:** the app uses only standard HTTPS, so `ITSAppUsesNonExemptEncryption` is `NO`.
