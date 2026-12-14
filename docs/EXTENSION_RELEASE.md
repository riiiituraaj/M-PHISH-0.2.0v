# Browser release · 0.4.0

**Internal developer testing only.** No extension has been submitted, approved or listed. A publisher identity, final store artwork, support channel, privacy URL, account service, approved extension ID and disclosure review are outstanding.

## Local build

From the root, run `npm --prefix extension ci` and `npm --prefix extension run package` with Python on PATH. Compare the ZIP SHA-256 against the adjacent .sha256 file. Extract m-phish-0.4.0-local.zip and use Load unpacked on the Chromium extensions page in a dedicated developer test profile. Select the directory containing manifest.json. Do not distribute unpacked setup instructions as consumer installation.

Choose Use local protection, then open an ordinary HTTP or HTTPS test page. The toolbar shows address coverage and can pause or resume checks. Supported main-page forms asking for passwords, one-time codes, payment or bank details and certain software links pause for review. Open Review action or the toolbar. Cancel when uncertain. Continue once applies to that pending action only and expires after 60 seconds. Reloading or changing a destination requires a fresh review.

If a page is unsupported, open a normal test website and reload after installation. Check the pause switch and one-hour exclusions. Embedded frames, script-driven transfers, background requests and binary contents are outside scope. A website can imitate or remove its own notices. Continue only in extension UI.

## Account-enabled builds

In a developer build choose Connect account, sign in if needed, then Approve connection. The status changes to Connected. Enable cloud checks separately. To switch accounts, disconnect, sign out on the website, then connect with the other account. Signing out revokes all browser grants on that account. Offline disconnect clears this device. Revoke browser access in web settings when online. Server status indicates authorization, not whether a particular device is currently online.

The developer source build uses localhost ports 3000 and 8000. Allowlist the actual unpacked ID in EXTENSION_IDS before starting the development API. Neither the fixed-service nor local runtime ZIP exposes manual service entry.

For the store build supply MPHISH_API and MPHISH_WEB as exact operator-owned HTTPS origins without trailing slashes, and MPHISH_ID as the assigned Chromium ID. Run `npm --prefix extension run package:production`. Match the API allowlist, web origin, dashboard build and store identity. Test that exact artifact in staging before submission. No production values were inferred. Do not submit the developer directory or local ZIP as a connected product.

## Permission justification and draft privacy disclosure

All builds use tabs to identify the current address, webNavigation to identify top-level documents and history changes, and storage for settings and temporary reviews. Broad HTTP and HTTPS top-frame content scripts are necessary for automatic checks and supported pre-submission pauses. They read structural attributes and categories. They do not record keystrokes or entered values. There is no remote script loader.

The local ZIP requests no additional API host permission. Connected builds use identity for [browser-mediated approval](https://developer.chrome.com/docs/extensions/reference/api/identity), one fixed service host and notifications for optional desktop warnings. Developer builds additionally support optional service permissions. Cloud consent allows navigation origins, form destination origins, field classes and counts to be sent. These can reveal browsing interests. Deep mode can create account investigations. See [privacy](privacy.md).

Authorization uses a random state and [S256 PKCE](https://www.rfc-editor.org/rfc/rfc7636.html), a 90-second single-use code and the precise Chromium callback. Access lasts up to 15 minutes. [Rotating renewal](https://www.rfc-editor.org/rfc/rfc9700.html) lasts up to eight hours from approval. [Session storage](https://developer.chrome.com/docs/extensions/reference/api/storage) keeps credentials in trusted extension memory across service worker suspension. Reconnect after browser restart, extension update or revocation. Independent review is pending.

## Store description draft

M-PHISH X checks website addresses and helps you review where a sensitive form or software download leads. Start locally without an account. See what was observed, what remains uncertain and how to cancel a supported action. Some pages and ways of sharing information are outside these checks.

## Verification evidence

See extension/release/manifest-local.json, extension/test-results/archive and artifacts/verification/integration.json. Archive images show genuine local test fixtures. Store-ready captions, localized assets and size approval are pending.
