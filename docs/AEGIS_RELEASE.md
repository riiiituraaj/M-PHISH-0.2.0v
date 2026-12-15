# M-PHISH X 0.4.0 · Project AEGIS

**14 December 2026 · Private engineering review · NO-GO for public release**

[Hosting and recovery](HOSTING.md) · [Integration ledger](INTEGRATION_LEDGER.md) · [Model manifest](model-manifest-v1.json) · [Home](../artifacts/aegis/screens/home-1440.png) · [Atlas](../artifacts/aegis/screens/atlas.png) · [Real CNN output](../artifacts/aegis/screens/research-inference.png) · [Extension](../extension/test-results/archive/popup.png)

## 1. Executive summary

**Implemented and verified** in local, controlled environments. The dashboard checks addresses locally, runs signed-in investigations and explains evidence and missing coverage. A Chromium extension works without an account. A developer build also pairs through Chromium with separate sharing consent. A CPU-trained hostname CNN performed actual worker inference and appeared in a real report. It missed 461 of 1,165 held-out phishing hostnames. The product excludes its output from decisions. See [dashboard evidence](../artifacts/verification/dashboard-integration.json), [pairing evidence](../artifacts/verification/signed-out.json) and [evaluation](../artifacts/aegis/evaluation.json).

## 2. Original repository

The supplied working tree contained an existing 0.3.0 review release, API, extension, website, AEGIS graph and receipts, queue, tests, research scripts and historical evidence. The initial web build, nine web tests, both TypeScript checks and 19 extension tests passed. Backend collection stopped with three import errors because services/observations.py lacked host_parts. Restoring the shared offline suffix parser unblocked the suite. A second integration problem was the dispatcher enqueuing a module-relative target. [jobs.py](../backend/app/jobs.py) now uses the importable job name. See the [baseline](../artifacts/aegis/baseline-summary.json) and [queue rehearsal](../artifacts/verification/services.json). No Git history was available.

## 3. Discovered resources

The CNN resources were Python training, inference, export and research code, with earlier result notes. Neither the source tree nor the previous release supplied reusable trained weights. No relevant Keras, ONNX, TensorFlow, Torch checkpoint, notebook, pretrained visual model, tokenizer file or labeled training corpus was recovered. Library samples and disposable serialized test fixtures were excluded. I trained a new experiment with the supplied v3 code. No replacement weights were downloaded. [Resource decisions](INTEGRATION_LEDGER.md).

## 4. Complete integration ledger

The [integration ledger](INTEGRATION_LEDGER.md) maps paths to contracts, dependencies, provenance, risks, validation, eligibility and destinations. The [inventory summary](../artifacts/aegis/inventory-summary.json) counts all workspace files at the pre-package snapshot. The private CSV records individual files. The [release inventory](../artifacts/release/0.4.0/source-inventory.json) records included files and hashes. The [SBOM](../artifacts/release/0.4.0/sbom.json) covers lockfile entries and excludes operating-system and browser internals.

## 5. CNN architecture and task

[train_url_cnn.py](../backend/app/services/ml/train_url_cnn.py) and [url_cnn.py](../backend/app/services/ml/url_cnn.py) implement hostname classification. V3 combines character and domain-role embeddings with a masked convolutional stem, gated residual depthwise convolutions at dilations 1, 2, 4, 8 and 16, max, mean, attention and name pooling, a 64-unit hidden layer and a scalar output. The experiment used 32 embedding dimensions, 32 channels, kernel width 5, one member, unweighted binary cross-entropy with logits and six CPU epochs. No image dimensions or image channels apply. The NumPy runtime needs no GPU or PyTorch.

## 6. CNN input and output

The [versioned manifest](model-manifest-v1.json) records the vocabulary, ordered role channel, artifact, dataset hashes, terms, threshold, calibration and runtime. Input is an int64 batch N × 2 × 253. Extract the hostname, trim, remove terminal dots, lowercase, IDNA-encode, remove one leading www., use private suffix boundaries, then left-pad aligned character and role sequences. Padding is 0, unknown character 1 and alphabet indices start at 2. Invalid or overlength inference hosts abstain. The published phishing label 0 maps to training positive 1. Logistic calibration maps the raw logit to a held-out estimate. The validation-selected threshold was 0.87747659. This estimate cannot verify a page, actor, recipient or transaction.

## 7. CNN inference verification

**Implemented and verified** for the research build. SHA-256, size, alphabet, dimensions, feature version, parser compatibility, calibration, finite arrays and warm-up are checked. Deployment expects model provenance. The loader uses data-only JSON. The [registry](../backend/app/services/ml/registry.py) admits one CNN task per process with a two-second caller deadline. A late native operation retains its slot until completion. Cancellation of a native kernel is not guaranteed. Models are cached within a process. A new worker child can incur a new cold load.

The pinned artifact is 146,332 bytes. The maximum NumPy versus PyTorch logit difference was 0.00000132. All 3,049 supported test hosts returned a score. A real signed-in investigation of example.com reported a 14.4% experimental estimate and an insufficient assessment. See [rendered diagnostic](../artifacts/aegis/screens/research-inference.png), [worker check](../artifacts/verification/dashboard-integration.json), [inference evidence](../artifacts/aegis/evaluation.json) and [failure, deadline and capacity tests](../backend/tests/test_model_registry.py).

## 8. CNN evaluation and reproduction

**Disabled** for production. Source data came from [Prasad and Chandra, PhiUSIIL Phishing URL Dataset, UCI, 2024](https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset), DOI 10.24432/C5Z90W, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changes include reduction to normalized hostnames, deduplication, conflict removal, label remapping, sampling and a grouped split. No corpus URL was visited. From 235,795 rows, 219,036 unique hosts remained after exclusions including 58 conflicting hosts. Random seed 42 selected 20,000 across 18,742 registrable domain groups. Training used 11,062, calibration 3,024, validation 2,865 and test 3,049. Rechecking membership found no group shared across splits. Campaign overlap, chronology and original labeling errors remain unresolved.

| Held-out measure | Result |
| --- | --- |
| TP, FP, TN, FN | 704, 7, 1,877, 461 |
| Precision, recall, F1 | 99.02%, 60.43%, 0.7505 |
| False-positive and false-negative rates | 0.372% and 39.57% |
| ROC AUC, PR AUC, Brier | 0.9011, 0.8978, 0.1029 |
| Coverage | 100% of these preprocessed test hosts, zero abstentions |
| 95% bounds used for release | Precision lower 97.98%, recall lower 57.59%, FPR upper 0.765% |

Validation and test failed the scoped gate. The required recall lower bound is 90%. The precision lower and false-positive upper targets are 95% and 1%. [Results and reliability bins](../artifacts/aegis/results.json) and [PR samples and coverage](../artifacts/aegis/evaluation.json) include the actual evidence. The feature logistic baseline reached 33.99% recall. On reconstructed HTTPS origins, quick rules requested review for 5 phishing and 0 legitimate hosts. The offline union with the CNN flagged 706 phishing and 7 legitimate hosts. Absence of a quick warning is inconclusive. This comparison has no page, recipient or interaction labels. It cannot measure AEGIS or multimodal effectiveness. No threshold was retuned on the test set.

Use a fresh environment with Python 3.12. The following reproduces the workflow. Use a new output directory for each run. Compare the input digest with the manifest. New platforms and changed inputs can produce different weights.

```sh
python -m pip install -r backend/requirements-dev.lock -r backend/requirements-cnn.lock
python -m backend.app.services.ml.train_url_cnn --download-phiusiil .test-tmp/aegis-uci --output .test-tmp/aegis-v3 --arch v3 --max-rows 20000 --epochs 6 --threads 4 --channels 32 --hidden 64 --device cpu
python scripts/evaluate_hostname.py .test-tmp/aegis-v3 .test-tmp/aegis-uci/PhiUSIIL_Phishing_URL_Dataset.csv --sha256 a2ca56919b8d6f9c3b28594da8de8ceec6b419d7a5aaa00571e80f71f3c92c02
```

The evaluation command fails closed on a different digest. Independently review a new run before using its digest. A future candidate requires a fresh date- and campaign-controlled holdout, measured coverage and an approved distribution process.

## 9. Other models

**Partially implemented.** The observation-based linear JSON adapter remains available for compatible validated artifacts. None qualified here. Offline logistic, forest, XGBoost, earlier CNNs, wide paths, n-grams and v4 research remain segregated. [Registry](../backend/app/services/ml/registry.py), [offline pipeline](../backend/app/services/ml/offline.py) and [ledger](INTEGRATION_LEDGER.md). No verified image weights or live external model was available.

## 10–12. AEGIS architecture, fusion and research

**10. Architecture.** [Analysis](../backend/app/analysis.py) joins validated origin, passive observations, browser-reported categories, identity, claims, privacy, download, campaign and model runs. [Graph and policy](../backend/app/services/context/aegis.py) represent source, scope, quality, observation time, limitations, redirects, forms, category and recipient edges. The existing 2.0 report retains its legacy graph. interaction-1, action-1 and analyzer-1 are separately versioned. Older reports can omit the new fields. No database schema change beyond 0005 was needed.

**11. Fusion.** Rules and traceable evidence drive the assessment. A qualifying observation or hostname prediction can contribute one warning floor. Ties favor the observation model. Unavailable configured models create a coverage gap. Experimental output receives no decision evidence ID. This deterministic policy has no learned consensus or demonstrated field advantage. See [tests](../backend/tests/test_model_registry.py).

**12. Research innovation.** Per-form actions separate viewing from sign-in, OTP, payment, personal details, submission and supported downloads. Missing recipients and limited identity conflicts have explicit states. Group withholding is an internal hypothetical check. Optional [receipts](../web/lib/receipt.ts) sort a restricted set of fields and evidence IDs before SHA-256. Users can verify integrity relative to a known checksum. Anyone can recompute it. No issuer signature or proof of legitimacy is implied. [Graph tests](../backend/tests/test_aegis.py) and [receipt download](../artifacts/verification/dashboard-integration.json). English [regional topics](../backend/app/services/claims/regions.py) use only eligible public titles and have no effect on risk. No official regional reference directory, validated multilingual warnings or large-scale ablation study is claimed.

## 13–17. Experience

**13. Liquid Glass.** [Styles](../web/app/globals.css) use layered translucent surfaces, etched edges, responsive typography, focus states and a reduced-motion path. Local fonts are Manrope and Instrument Serif. [Phone](../artifacts/aegis/screens/home-390.png) and [desktop](../artifacts/aegis/screens/home-1440.png).

**14. AEGIS Core.** [Original SVG artwork](../web/components/core.tsx) combines layered planes, a suspended crystal, motion, pointer response and scan state. It functions with WebGL disabled. Animation does not represent fabricated network activity. [Visual check](../artifacts/aegis/performance.json).

**15. AEGIS Atlas.** [Atlas](../web/components/atlas.tsx) uses real nodes and edges with a selected neighborhood, filtering, zoom, reset, keyboard controls, provenance and a complete text list. [Captured report graph](../artifacts/aegis/screens/atlas.png). Large campaign exploration and cross-user graphs are outside scope.

**16. Website.** [Home and dashboard](../web/app/page.tsx), [report](../web/components/report.tsx) and [settings](../artifacts/aegis/screens/settings.png) connect local address checks, investigation progress, history, report detail, exports and account controls. Synthetic examples are marked. [Queue](../artifacts/aegis/screens/queued.png) and [report](../artifacts/aegis/screens/report.png).

**17. Extension.** [Welcome](../extension/test-results/archive/onboarding.png), [popup](../extension/test-results/archive/popup.png) and [review](../extension/test-results/archive/review.png) are actual controlled Chromium captures. The extension starts paused until activation. Users can start locally, pause, exclude a site, cancel, or review a supported action once. The local ZIP has no cloud permission or connection. See [installation and scope](EXTENSION_RELEASE.md).

## 18–20. Connection, security and privacy

**18. Automatic pairing.** Implemented and verified on the developer build. [Connection code](../extension/src/connection.ts) and [server grants](../backend/app/core/browser.py) bind Chromium callback, state, S256 and approval. The [content script](../extension/src/content.ts) checks the exact in-flight first-party approval document at trusted submission time, when Chromium supplies the frame and document IDs. The signed-out case passed after this fix. [Already signed in](../artifacts/verification/integration.json), [signed out and worker restart](../artifacts/verification/signed-out.json), [account change and offline disconnect](../artifacts/verification/account-change.json). Sharing still requires separate consent. Production identity remains unavailable.

**19. Security.** Tested controls include owned investigations, expiry, deletion, queue replay, cancellation, stale review rejection, bounded inference and fail-closed artifact handling. [Service checks](../artifacts/verification/services.json), [extension checks](../extension/test-results/archive/browser-results.json), [test report](../artifacts/verification/backend.xml). The packaged secret-pattern report and SBOM are adjacent to the ZIP. [Local dependency integrity](../artifacts/verification/dependency-integrity.json) matched 88 Python pins, 3,602 installed runtime files with recorded hashes and 97 npm integrity entries. Unhashed files and the source of installed metadata remain outside that check. [Operator provisioning tests](../backend/tests/test_provisioning.py) cover ordinary and administrator roles with signup closed. There is no current independent security audit, Linux isolation attestation, full dependency clearance or formal privacy assessment. Historical audits were excluded. Inline script support remains in the dashboard policy.

**20. Privacy.** The initial address check runs locally. A signed-in investigation sends an origin. Cloud extension checks can disclose origins, counts, categories and supported action types. The service can retain titles, hashed endpoint identifiers and owned reports. A collector may process public HTML transiently. Hosts and hashes can be identifying. Downloads remain after server deletion. See [privacy and retention](privacy.md). An embedded frame, script-only submission or altered browser page is outside guaranteed interception coverage.

## 21–23. Executed verification

**21. Tests.** [Aggregate results](../artifacts/verification/results.json) and [unit summary](../artifacts/verification/unit-summary.json) record 161 Python and research tests, 9 web tests and 19 extension tests, with zero skips. Ruff, type checks, Next build and extension packaging passed. One Starlette TestClient deprecation warning remains. The aggregate used installed dependencies with --skip-install. An [isolated rebuild](../artifacts/aegis/rebuild.json) with fresh npm installs reproduced the extension ZIP byte for byte. The final [mobile privacy page](../web/artifacts/browser/privacy.png) and sample reports were rechecked with web units, type checking, a production build and the browser matrix. The exact [runtime ZIP](../extension/test-results/archive/browser-results.json) passed 8 loaded cases, and the [developer extension](../extension/test-results/browser-results.json) passed 9. [PostgreSQL 17.12 and Redis 7.4.11](../artifacts/verification/services.json) passed 12 isolated checks including capacity, restart, lease replay, restore and migration reversal. [Full local smoke](../artifacts/aegis/stack.json) covered the HTTP dashboard, API, dispatcher and RQ SimpleWorker. The Chromium account tests use SQLite and a direct worker separately.

**22. Visual quality.** [Chromium](../web/artifacts/browser/results.json), [Firefox](../web/artifacts/browser/firefox/results.json) and [WebKit](../web/artifacts/browser/webkit/results.json) each passed eleven UI checks against a controlled API. Axe reported zero violations across 13 states per engine and four states per extension build. Manual checks including contrast and assistive technology remain. Captures and automated checks covered 320, 390, 768, 1280 and 1440 widths, keyboard activation, reduced motion, pointer response and disabled WebGL. No physical-device or human accessibility certification was conducted.

**23. Performance.** [Visual run](../artifacts/aegis/performance.json) sampled LCP 1,748 ms, CLS 0.00543, 130,712 script transfer bytes and a 16.7 ms median and 16.8 ms p95 frame interval over 90 frames. [Rule benchmark](../artifacts/verification/rule-benchmark.json) measured 1,000 in-process checks at median 0.040 ms and p95 0.098 ms. [Browser overhead](../artifacts/verification/browser-cost.json) sampled median CPU 1,508 ms without and 1,582 ms with local checks over twelve navigations per profile. [CPU inference](../artifacts/aegis/evaluation.json) measured 302.6 ms cold load and warm-up, 1.064 ms median, 1.664 ms p95, and an observed process RSS increase of 9,273,344 bytes. Results are lab samples with no field INP, concurrent throughput or production SLA.

## 24–28. Deployment and artifacts

**24. Architecture.** [Production Compose](../deploy/compose.production.yml) separates migration, web, API, dispatcher, RQ worker and collector. PostgreSQL and Redis remain private. [Configuration checks](../artifacts/aegis/compose-check.json) passed for local, production and optional model overlay. The isolated Docker Desktop build stalled when C drive space ran out. I stopped my build and preserved the existing installation. Build layers may remain. No production container launch or Linux firewall rehearsal was completed. The [Caddy 2.11.9 validation and HTTPS smoke](../artifacts/aegis/proxy-check.json) passed on loopback with temporary TLS, closed registration, an ordinary provisioned account, private readiness, a Secure cookie and a real queued job taking 3.621 seconds. The original configuration was validated separately from the loopback adaptation. No public certificate or DNS was used.

**25. Hosting measurements.** [Sampled resources](../artifacts/aegis/resources.json) show 622,788,608 bytes peak combined RSS, 3.906 observed CPU seconds over 8.984 seconds and a temporary database cluster of 57,929,540 logical bytes. One queued investigation took 3.605 seconds. Shared memory can be counted repeatedly. No collector, container or CNN was included in that run. No production minimum follows from these figures.

**26. Artifacts.** The workspace directory `artifacts/release/0.4.0/` holds `m-phish-source-0.4.0.zip`, `m-phish-0.4.0-local.zip`, SHA256SUMS, extension and model manifests, inventory, SBOM, summary and pattern scan. Extract the source ZIP for working document links, test evidence and screenshots. Verify `sha256sum --check SHA256SUMS` from the release directory. The packaging command reads back both archives. Its configured patterns cannot detect every secret.

**27. Distribution.** Local testing only. The [MV3 build](../extension/scripts/build.cjs) requires fixed operator-controlled HTTPS origins and a real assigned Chromium ID for a connected release. No public ZIP, listing, approval or external upload exists. The [store draft](EXTENSION_RELEASE.md) includes permissions and disclosure text.

**28. Confidentiality.** A local technical disclosure is held separately in the private workspace. It distinguishes existing implementation, candidate mechanisms, unresolved overlap and evidence gaps. The [comparison](COMPARISON.md) is a documentation review. No patent clearance or filing is claimed.

## 29–36. Decision and operator handover

**29. Remaining engineering.** Validate the actual Linux container stack, proxy, egress restrictions, restoration, load, real extension identity and hosted consent flow. Establish current independent assurance, support, account recovery, field usability and accessibility. A fresh labeled evaluation is required before claiming protection efficacy.

**30. Disabled features.** Ungated CNN decisions, missing observation weights, visual/OCR, unreviewed language packs, active RDAP enrichment and external AI are disabled. Issuer-signed receipts, a verified regional authority directory and measured multimodal gains are not implemented.

**31. External blockers.** Host capacity and free disk, domain and TLS, approved images and identities, private data services, operator credentials, licensing and disclosure decisions, store publisher and professional review remain outstanding. No user database or external service was deployed.

**32. Environment.** See the [complete variable table](HOSTING.md) and the [production template](../deploy/production.env.example). Never commit real values. Keep unapproved models off.

**33. Hosting commands.** Follow [local, staging, production and rollback commands](HOSTING.md). They cover building, configuration checks, migration, health, smoke and extension packaging. The hosted smoke uses an isolated account. The private local ZIP is ready for developer evaluation.

**34. Operator actions.** Verify the release hashes. Resolve rights and disclosure review. Provision the controlled environment and identities. Rehearse backup and rollback. Run the staging commands and validate the remaining engineering gates. Build and retest the exact connected ZIP before seeking store approval. Obtain a separate production go decision before opening traffic.

**35. Classification.** Private development release 0.4.0. Implemented and verified within the local boundaries above. Production readiness is partially implemented.

**36. Recommendation.** **GO for isolated internal evaluation. NO-GO for public deployment, connected store distribution or CNN-backed decisions.**

## Current local container verification addendum · 14 December 2026

The recovered `m-phish-docker-check` deployment was rechecked after the collector was found on a normal bridge network without an effective firewall. The local Compose configuration now places the collector alone on an internal IPv4-only network, with no default route, read-only root filesystem, all Linux capabilities dropped and `no-new-privileges`. API and worker containers share that internal network to reach the collector. Only those three containers were recreated without rebuilding; PostgreSQL and Redis volumes were not changed.

Runtime verification is recorded in [hardening-check.json](../artifacts/verification/hardening-check.json). It confirmed the collector's internal network, disabled IPv6, absent default route and container hardening. API health and readiness returned HTTP 200 with database and queue available; the frontend returned HTTP 200; API and worker could reach the collector health endpoint. All seven containers remained running and all four existing persistent volumes remained present. No live page request was made.

This verifies the collector's **local internal network and absence of a default IP route**, not the production Linux firewall or controlled outbound web access. Docker DNS forwarding was not tested. Public collection is intentionally unavailable in the local Compose stack. Production firewall enforcement, DNS behavior, allowed public egress and Linux staging remain unverified. The release classification therefore remains **NO-GO for public deployment**; the CNN also remains ineligible for risk decisions.

## Phase II multimodal implementation addendum · 14 December 2026

The repository now has a factual modality matrix in [MULTIMODAL_CAPABILITY_MATRIX.md](MULTIMODAL_CAPABILITY_MATRIX.md). Backend text and file-metadata assessment contracts return the shared `trust-1` shape and explicitly abstain instead of inventing a score. Local email, SMS, document and QR language-rule analysis remains advisory and does not verify sender identity. File metadata analysis reports executable/script metadata without claiming file-content scanning.

The dashboard and extension share the same client parser and assessment contract. The parser rejects mismatched assessment or target IDs and suppresses stale or insufficient scores. Full verification passed: **184 Python/CNN tests, 12 web unit tests, web typecheck and production build, 19 extension unit tests, and extension local package/build**. The Docker loopback demo API completed eight synthetic scenarios: five returned insufficient evidence and three returned the actual bounded fixture Trust Score (identity mismatch 6/Critical Risk; privacy heavy 38/High Risk; suspicious login 38/High Risk). The evidence is recorded in [phase2/demo-evidence.json](../artifacts/phase2/demo-evidence.json).

Remaining external blockers are unchanged: licensed temporal real-world data, CNN release gates, production Linux DNS and egress proof, authorized live staging, independent security review, hosted identities and publication approvals. The release verdict remains **NO-GO for public deployment**.

## Live collection follow-up

The collector now reports structured acquisition outcomes, including explicit offline mode, transient DNS resolver failure, name-not-found, network-policy denial, timeout, TLS, HTTP and parsing failures. The worker's DNS probe is bounded separately from HTML acquisition; successful public DNS observations remain in domain evidence when collection fails. The Trust domain and page modalities preserve the separate outcomes. Dashboard and extension copy now shows the acquisition reason, and a completed queue job is no longer presented as a complete assessment when evidence is insufficient or coverage is partial.

Local Compose remains offline. Production has an offline default and a separate Linux-only live overlay. The overlay requires fresh host egress attestation; a firewall script allows only reviewed DNS and bounded HTTP(S) from the collector and DNS plus collector access from the worker. A Linux verifier checks actual blocked-egress counters and allowed controlled acquisition before creating a five-minute attestation. None of those Linux checks has been run from this Windows host. Do not enable the overlay or repeat the `hirist.com` investigation until the staging verifier succeeds.

The current Windows Docker runtime still contains earlier images, and source changes have not been rebuilt into running containers. Host C: has approximately 2.4 GB free; no image build or cleanup was attempted. Browser registration/login/pairing/logout acceptance and source-to-runtime parity therefore remain unverified. The current assessment remains **NO-GO for public deployment**.
