# Comparison scope • December 2026

This is a documentation review. No sites, private URLs or test accounts were submitted to comparison services. Vendor descriptions establish advertised behavior only. No feature absent from a description is assumed missing.

| System | Documented capability or marketing claim | Verification boundary |
| --- | --- | --- |
| [Netcraft](https://www.netcraft.com/resources/apps-and-extensions/browser-extension) | Browser warnings and user reporting | Vendor description, effectiveness unverified |
| [Guardio](https://guard.io/faq) | Browser protection and predictive detection | Vendor marketing claim, unverified here |
| [VirusTotal](https://docs.virustotal.com/reference/scan-url) | URL submission and analysis ID with disclosure about dataset inclusion | Published interface, no API experiment |
| [Google Safe Browsing](https://developers.google.com/safe-browsing/v4) | URL checks against unsafe resource lists | Published interface, no comparative trial |
| [urlscan.io](https://docs.urlscan.io/pages/visibility) | Visibility settings for submissions | Documented controls, no test submissions |
| [url.vet](https://url.vet/how-it-works) | User-initiated website checks | Documented behavior only |
| M-PHISH X | Local address review, scoped reports, supported action review and separate coverage | Locally verified fixture behavior. See AEGIS_RELEASE.md |
| Proposed M-PHISH evaluation | Action-level precision, missed events, legitimate warning burden, bytes disclosed, origin coverage and latency | Unmeasured on matched real observations |

A fair comparison requires rights to the same time-stamped data, explicit service authorization, comparable inputs, identical action labels, disjoint campaign groups, frozen thresholds and a documented treatment of unavailable results. Report confidence intervals and separate browser and network costs. No superiority finding is supported.

The evaluated extension can pause supported submissions, show the destination and require an extension-side decision. The server preserves per-form limits and permits a minimized unsigned export. [Real-time URL checks](https://developers.google.com/safe-browsing/reference/Real.Time.Mode) and [scan visibility controls](https://docs.urlscan.io/pages/visibility) illustrate separate design choices. A fair comparison would hold destinations, user actions, coverage and prior knowledge constant, measure both legitimate friction and missed events, and report data disclosed per mode. No competitive ranking is established.
