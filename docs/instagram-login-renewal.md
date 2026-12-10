# Instagram Login: automatically renewable credentials

The existing Facebook Login token exchange stays as the default. The new mode
uses Meta's [Instagram Business Login and long-lived refresh flow](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login).
It needs one initial Instagram authorization, then refreshes via the existing
weekly Token Refresh workflow dispatch. It cannot restore an expired or
revoked grant. A newly issued Instagram token must be at least 24 hours old
before its first refresh. No change to the publishing cadence or queue happens
during preparation.

## Stage while production stays on its current credentials

1. Under your Meta app's **Instagram > API setup with Instagram login**,
   authorize the intended professional account using the necessary publishing,
   basic, and insights permissions. Use a **long-lived Instagram Login** token,
   not a Facebook Login or short-lived token. Use the account ID returned by
   Instagram Login; do not assume the Facebook Login ID is interchangeable.
2. Enter the token into the repository Actions **secret**
   `IG_LOGIN_ACCESS_TOKEN`, and add Actions **variables**
   `IG_LOGIN_ACCOUNT_ID` and `IG_EXPECTED_USERNAME`. Do not share tokens in chat,
   log output, or source control. Leave `IG_AUTH_MODE` unchanged.
3. Run **Token Refresh — Meta/Instagram (Weekly)** with **verify_only** checked.
   That run only reads the named account, quota endpoint, and (when available)
   sample video reach. It does not refresh, post, change a secret, or touch
   the publishing queue. A successful sample does not verify historical
   Facebook-scoped media IDs: check outstanding measurements separately.
4. Before setting `IG_AUTH_MODE=instagram`, inspect the production Google Sheets
   queue and the live account. Hold the publisher or explicitly resolve overdue
   ready items and reserved items; the recurring publish workflow may post due
   rows immediately once authorization works. Do not use Publish as a test.
5. Keep the weekly dispatcher active. The first refresh run must be at least
   24 hours after the initial issuance. It confirms the account and quota
   again for the refreshed token and stores it only as `IG_LOGIN_ACCESS_TOKEN`.
   The existing restricted `GH_PAT` needs repository Secrets write access.
   Logs report only safe status and estimated expiry, not credentials. Verify
   the first refresh run before considering automatic renewal confirmed.

Rollback: pause publishing before changing credentials. Remove
`IG_AUTH_MODE` to use the previous Facebook credentials if they are still
authorized; never use the old mode to recover revoked credentials. The old
secret is not overwritten by the Instagram Login refresh path.
