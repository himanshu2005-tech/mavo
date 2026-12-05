# Privacy release checklist

The canonical notice is [PRIVACY.md](../PRIVACY.md). The app bundles that exact file
for an offline reader in Settings, setup, sign-in and Google connection disclosure.
Reading it never changes grants or implies agreement to a new data flow.

Before public distribution:

- Identify the actual operator/controller and verify the private privacy/deletion
  contact process. The maintainer-approved address is `hello.mavodev@gmail.com`;
  ensure it is monitored and document support-email retention before release.
- Publish the notice at a stable, public HTTPS URL; use that URL in the Google/Firebase
  app configuration and product listing. A repository file or an offline dialog alone
  is not a completed public OAuth setup.
- Review applicable law, lawful bases, age requirements, rights-request handling,
  incident reporting and international transfers with qualified advice. This document
  and its tests are not a legal-compliance certification.
- Check every configured AI provider's retention/training terms before it receives
  Workspace data. Do not claim all BYOK/routing providers automatically satisfy
  Google's Limited Use requirements. Obtain the applicable OAuth/security review.
- Document production infrastructure/access logs, backups and retention. The reference
  gateway's cache expiry is lazy and is not a promise that third parties delete data.
- Explain credential exchange through the publisher and the distinction between
  Firebase identity, resource consent and Crew/action grants.
- Include browser profiles, screenshots/page snapshots in replay traces, audit records,
  Knowledge copies and provider-side records in the deletion/support procedure.
  Do not describe DPAPI tokens as full-database encryption or uninstall as secure erase.
- Keep visible, context-specific disclosures at connection and grant time. A privacy
  policy alone does not replace permission controls or consent.

Primary policy references reviewed for this notice:

- [Google Workspace user data and developer policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy)
- [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy)

The description is based on this repository, not on unverified assumptions about an
operator's deployed service. Re-review the notice when storage or integrations change.
