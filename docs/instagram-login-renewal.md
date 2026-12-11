# Instagram Login: automatically renewable credentials

The existing Facebook Login token exchange stays as the default. The new mode
uses Meta's [Instagram Business Login and long-lived refresh flow](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/business-login).
It needs one initial Instagram authorization and an unattended weekly trigger.
Do not assume a run labeled workflow_dispatch was manually started or that an
external dispatcher will keep running. Renewal cannot restore an expired or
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
5. Choose exactly one weekly trigger. If a verified external dispatcher is
   already running, keep it and leave `IG_REFRESH_TRIGGER` unset. Otherwise, with
   `IG_AUTH_MODE=instagram`, set the Actions variable `IG_REFRESH_TRIGGER=native`
   for the GitHub schedule (Sunday 01:17 Baghdad / Saturday 22:17 UTC). First
   make sure there is no separate scheduler directly running the Python script.
   Native mode ignores write-capable workflow dispatches; `verify_only` still works.
   Do not enable the native trigger until the token is at least 24 hours old.
6. Check the first unattended run. The script confirms the account and quota
   again for the refreshed token and stores it only as `IG_LOGIN_ACCESS_TOKEN`.
   The existing restricted `GH_PAT` needs repository Secrets write access.
   Logs report estimated expiry, not credentials. Confirm the run started
   unattended and Meta returned a fresh lifetime and the secret write succeeded.
   GitHub can disable native schedules after 60 days of repository inactivity
   for public repositories; periodic refresh runs alone are not proof the
   schedule will remain enabled indefinitely.


Rollback: clear `IG_REFRESH_TRIGGER` to disable native refresh before switching
back to any external dispatcher. Pause publishing before changing credentials. Remove
`IG_AUTH_MODE` to use the previous Facebook credentials if they are still
authorized; never use the old mode to recover revoked credentials. The old
secret is not overwritten by the Instagram Login refresh path.
