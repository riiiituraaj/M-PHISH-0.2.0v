# Architecture

The dashboard authenticates with opaque HttpOnly SameSite=Strict cookies. The browser grant and account lifecycle is described in EXTENSION_RELEASE.md. Passwords use Argon2; session tokens are stored hashed. Every investigation query includes its owner. Legacy anonymous rows are quarantined rather than assigned an invented owner.

An investigation POST commits an owned database job. The dispatcher submits queued work to Redis/RQ; a conditional database lease prevents duplicate publication. Attempts are bounded to three. Cancellation/deletion invalidates publication even when a worker finishes later. Separate API, dispatcher and worker processes replace in-process background scanning. Production requires PostgreSQL and Redis; SQLite is development/test only.

The worker calls a separately isolated collector. It validates all DNS answers and each redirect, connects to an approved numeric peer with TLS hostname verification, and limits bytes, hops and time. A killable subprocess bounds DNS and slow-read stalls. The collector holds no account/queue/provider credentials. `deploy/collector-firewall.sh` supplies Linux host egress restrictions; actual deployment enforcement is still unverified.

The analysis pipeline retains URL, domain/transport, webpage, identity, privacy, synthetic-language, claim, download, campaign, graph, trust, ML and explanation families. Client observations are separate from server facts. No page HTML, input values or screenshots are stored in reports. Evidence has stable IDs, provenance, availability and timestamps. Unavailable modules cannot be silently interpreted as safe. Specific campaign similarity is owner-scoped and does not establish attacker identity.

In production, ML inference accepts only a checksum-pinned pure-JSON artifact with a passing release gate. Training/calibration/evaluation are offline commands. No usable validated artifact is bundled. Optional AI selects existing evidence IDs; it cannot change scores or introduce new claims. Optional visual rendering requires explicit consent and a separately provisioned Linux Playwright/OCR runtime; current production images do not provide that optional stack.

Version 0.3.0 adds the separately versioned interaction-1 graph and action-1 assessments to completed reports. Keep the existing context_graph section available to 2.0 readers. Distinguish reported aggregates, observed form bindings, inferred relationships and limitations. See backend/app/services/context/aegis.py. Stored reports remain point-in-time observations. Refresh by requesting another check.

Version 0.4.0 adds analyzer-1 records with scope, status, timing, limitations, references and optional model metadata. Local research mode may display a gated-out CNN estimate with a diagnostic node. Only an eligible estimate can influence the score. Legacy reports can omit this section. See [release scope](AEGIS_RELEASE.md) and [hosting requirements](HOSTING.md).
