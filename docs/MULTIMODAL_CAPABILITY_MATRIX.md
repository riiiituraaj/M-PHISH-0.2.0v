# M-PHISH X Multimodal Capability Matrix

**Assessment:** 14 December 2026  
**Scope:** Current repository and the verified local runtime. This is an implementation audit, not a claim of real-world detection efficacy.

| Modality | Current status | Implementation evidence | Integration and limits |
|---|---|---|---|
| URL lexical intelligence | Fully implemented and verified | `backend/app/analysis.py`, origin-only lexical features and tests | URL-only quick checks contribute bounded findings; private paths and queries are omitted. |
| CNN / machine learning | Research only | Dual-hostname and page-artifact infrastructure, registry and model-card evidence | Excluded from Trust Score by policy; hostname-only and page-assisted gates remain incomplete. |
| Domain intelligence | Independently integrated, live-gated | Bounded worker DNS probe, domain analysis, and independent registration cache | DNS survives page-collector failure; it is disabled unless the worker has a fresh host egress attestation. |
| DNS intelligence | Implemented with typed outcomes, live-gated | Worker DNS and collector DNS classification; public-answer validation | Transient resolver failure is distinct from name-not-found. Neither worker DNS nor page acquisition is enabled in the local offline stack. Linux staging enforcement remains unverified. |
| TLS intelligence | Implemented but unverified live | Collector certificate/hostname validation | Requires public collection and an independently controlled site. |
| HTML / DOM structure | Implemented but incompletely integrated | Passive collector and webpage analyzer | Static observations only; dynamic scripts are not executed. |
| Screenshot and visual | Implemented but blocked | Linux-only bounded HTML renderer and visual hash | Rendering/OCR is disabled in production and external Linux verification is incomplete. |
| OCR and semantic | Partially implemented | Optional Tesseract brand-term extraction | Brand terms do not establish identity; standalone screenshot upload is not yet a deep verdict. |
| Brand and identity | Implemented but incompletely integrated | Identity catalog and mismatch analysis | Catalog coverage is limited; provider authorization is not independently established. |
| Threat intelligence | Implemented but unverified | Local snapshot lookup and freshness metadata | Match is advisory; no continuously maintained external provider is certified. |
| Redirect intelligence | Fully implemented and verified in fixtures | HTTP redirect chain checks in the collector | Live redirection depends on network access and fixture coverage. |
| Behavioral / AEGIS | Fully implemented in supported browser actions | Dynamic action evaluation and context graph | Covers supported form, sensitive field and executable-download actions; unseen frames/actions remain excluded. |
| Download intelligence | Implemented but incompletely integrated | Filename, MIME and extension analysis | Bytes are not fetched or scanned; metadata-only results abstain. |
| Email and SMS text | Implemented as local advisory analysis | `TextAssessmentRequest` and local language-rule evidence | No sender verification or supervised communication model; explicit insufficient-evidence result. |
| QR content | Implemented locally in the dashboard and browser | Browser QR decode plus local text-origin extraction | Decoded text is not a sender-authentication verdict. |
| Screenshot input | Not fully implemented | Page renderer exists; standalone capture contract is incomplete | Do not advertise a completed standalone screenshot verdict. |
| Safely supported file metadata | Fully implemented for metadata-only mode | `FileMetadataRequest`, extension/MIME/size/digest handling | Never claims file-content scanning; executable or script metadata abstains with guidance. |
| Browser interaction | Fully implemented and verified in controlled browser tests | Consent-gated observations and action-level evaluation | Password, OTP, card, banking and supported download actions only; no sensitive values are collected. |

## Trust Score status

The authoritative `trust-1` contract is shared by the web dashboard and Chromium popup. It is produced by the backend and includes assessment ID, canonical target, bounded 0–100 score or explicit unscore, classification, confidence, coverage, modalities, findings, critical actions, methodology, model versions and timestamps.

The Python trust policy is deterministic and transparent: it starts at 70, counts the strongest finding per cause, excludes conflicting evidence, applies critical caps and abstains or reports insufficient evidence when support is too limited. Research CNN outputs never enter the score.
