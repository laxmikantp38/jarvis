# Runbook: give Kabir read-only Google Analytics, Search Console and Merchant Center access

Kabir reads GA4, Search Console and Google Merchant Center for ghumr.in. Read-only. One Google
service account; its JSON key lives only in the OS keychain. Do this once; it takes about 15 minutes.

## 1. Create the service account (Google Cloud)

1. Open https://console.cloud.google.com and pick (or create) a project, e.g. "ghumr-reporting".
2. APIs & Services > Library: enable **Google Analytics Data API**, **Google Search Console API** and **Merchant API**.
3. IAM & Admin > Service Accounts > Create service account, name it `kabir-reporting`.
   Give it **no** project roles (it needs none).
4. Open it > Keys > Add key > Create new key > JSON. A file downloads. Treat it as a password:
   do not email it, commit it, or paste it into chat.

Note the service account email (looks like `kabir-reporting@<project>.iam.gserviceaccount.com`).

## 2. Add it to GA4 (Viewer)

GA4 > Admin > Property access management > + > Add users: paste the service account email, role
**Viewer**, untick "Notify new users by email", Add.

Property id: GA4 > Admin > Property settings > **Property ID** (a number, e.g. `123456789`).
Use the number only, not the `G-XXXX` measurement id.

## 3. Add it to Search Console (Restricted)

Search Console > the ghumr.in property > Settings > Users and permissions > Add user: the service
account email, permission **Restricted** (read-only). Note exactly how the property is listed:
`sc-domain:ghumr.in` for a Domain property, or `https://ghumr.in/` for a URL-prefix property.

## 3b. Add it to Merchant Center (the lowest role that can read)

Merchant Center > Settings (gear) > People and access > Add person: the service account email.
Give it the **lowest role that can read products and reports** (Standard / read-only access;
not Admin). Kabir never writes: the code only sends GETs and the one read-only `reports:search`
query. Google has no read-only OAuth scope for Merchant, so the `content` scope is requested;
the role you give here is what really limits it, so do not leave it as Admin.

Then two one-time steps Google requires for the Merchant API:

1. Enable **Merchant API** in the same Google Cloud project (APIs & Services > Library).
2. Register the Cloud project with the Merchant account. A person (an Admin of the Merchant
   account, not the service account) signs in with OAuth Playground and calls
   `POST https://merchantapi.googleapis.com/accounts/v1/accounts/<ACCOUNT_ID>/developerRegistration:registerGcp`
   with the Cloud project id. This is a one-off setup call made by a person, never by Kabir.

The account id is the number at the top of Merchant Center (e.g. `5871681161`).

## 4. Store the key (never in a file)

```
python run.py --set-secret google_reporting_sa
```

Paste the whole content of the downloaded JSON when asked (it is stored in the OS keychain under
service `aos`, name `google_reporting_sa`; nothing is printed). Then **delete the downloaded JSON
file** (and empty the recycle bin).

## 5. Two lines in config.toml

```
[growth]
ga4_property_id = "123456789"
search_console_site = "sc-domain:ghumr.in"
merchant_account_id = "5871681161"   # numeric Merchant Center account id
```

Leave them empty and Kabir simply reports "not connected". Restart the service after editing.

## 6. Verify

```
python run.py growth-report --check-google
```

It makes a small read call to
each API (Merchant: the account, then the product list, counted) and prints only status and counts:

```
Google Analytics 4: OK (0 rows returned)
Search Console: OK (1 rows returned)
Merchant Center: OK (3,118 products)
```

`failed - not connected` = key or config missing. `refused access (403)` = the API is not enabled,
or the service account is not added on that property. `rate limiting (429)` = wait and retry.
A new Viewer role can take a few minutes to apply.

Then run `growth-report --kind weekly` (reads the real Business API as well) or press "Refresh
weekly report" on the Growth tab: the Traffic, Search and Google Shopping sections should appear. The Google Shopping section is in the weekly report only (it reads the whole product feed, a dozen or so calls).

## What to remember when reading the numbers

- GA4 counts only visitors who accepted analytics cookies, and never staff or localhost. Sessions
  are a floor; the visit-to-order rate is labelled **estimated** and called **too thin** under
  100 sessions or 30 orders.
- Search Console data lags about two days; Kabir reads India only, last 28 days.
- Revoke access any time: remove the email from the GA4 property and the Search Console users,
  and delete the key in Google Cloud.
- Merchant Center numbers are about the **feed** Google holds, not the shop. Data lags by a day or
  more; the performance window ends two days back. Impressions and clicks are on Google surfaces,
  not visits or orders. If the performance report is refused or empty, the report says
  "not available" and shows no number. Products pointing at another site (e.g. the Bazaar feed in
  the same account) are counted separately and left out of the shop's figures.
- Kabir's Shopping recommendations (disapproved products; Google correcting availability or price)
  are proposals only: fixing the feed or hiding products that cannot be bought is the shop's job.
  There is no spend and paid advertising stays disabled.
