# App Review notes: SpendLens for iPhone

## Signing in

SpendLens is invite-only: a person signs in with a 6-digit code sent to an email on the owner's list. The reviewer can't receive those codes, so on the sign-in screen:

1. Tap **Use an access key instead**.
2. Enter the reviewer's access key, given in App Store Connect under **App Review Information > Sign-in required**. The key is never kept in this repository.

## What to try (2 to 3 minutes)

1. **Add a receipt:** tap **Choose a photo** and pick a photo of any shop receipt. After up to a minute, SpendLens shows the shop and total it read.
2. **Budget:** tap **Set budget** and enter 5000. The figures show what is left this month.
3. **Kinds and months:** the receipt shows under This month by kind and Spend by month.
4. **Delete a receipt:** swipe it to the left and tap Delete.
5. **CSV:** tap Get the receipts as a CSV, then Share.
6. **Delete my account:** at the bottom of the home screen. It removes every receipt, photo and the budget, on the web too.

## Notes for the reviewer

- The camera is asked for only when Take a photo is tapped, and the app works without it.
- Receipts are read by Anthropic's Claude API; nothing is shared with anyone else, and there are no ads or tracking.
- The privacy policy is at the Privacy policy link in the app, and on the web at `/privacy`.
