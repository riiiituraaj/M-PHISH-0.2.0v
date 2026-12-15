"""The authoritative website score. Legacy risk indicators never enter as totals."""

from datetime import datetime, timedelta
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import AwareDatetime, Field

from ...contracts import StrictModel
from ..observations import normalized_host, registrable_domain
from .intelligence import lookup

VERSION = "trust-policy-1"
BANDS = (
    (90, "High Observed Trust"),
    (75, "Generally Trustworthy"),
    (50, "Caution Advised"),
    (25, "High Risk"),
    (0, "Critical Risk"),
)
LABELS = {
    "url": "Address",
    "model": "Machine learning",
    "domain": "Domain infrastructure",
    "transport": "Transport security",
    "dom": "Page structure",
    "visual": "Visual inspection",
    "language": "Language",
    "action": "Interactions",
    "intelligence": "Threat intelligence",
    "identity": "Identity",
    "navigation": "Redirects",
    "download": "Downloads",
    "communication": "Message or QR",
}
State = Literal[
    "available",
    "unavailable",
    "pending",
    "not_applicable",
    "failed",
    "partial",
    "stale",
    "research_only",
]


class Modality(StrictModel):
    label: str
    state: State
    detail: str


class Finding(StrictModel):
    id: str
    modality: str
    source: str
    observation: str
    explanation: str
    group: str
    direction: Literal["risk", "support", "context"]
    reliability: Literal["reported", "observed", "derived", "reviewed"]
    confidence: Literal["limited", "moderate", "strong"]
    observed_at: AwareDatetime
    expires_at: AwareDatetime
    rule_version: str = VERSION
    verification: str
    privacy: Literal["redacted"] = "redacted"
    proposed_points: int
    points: int = 0


class Trust(StrictModel):
    contract_version: Literal["trust-1"] = "trust-1"
    methodology: str = VERSION
    input_type: Literal["website", "email", "sms", "document", "qr", "file", "browser_action"] = (
        "website"
    )
    assessment_id: str
    target: str
    scope: Literal["quick", "deep"]
    state: Literal["assessed", "insufficient", "pending", "unavailable", "stale"]
    score: int | None = Field(ge=0, le=100)
    classification: str
    confidence: Literal["Limited", "Moderate", "Strong"]
    coverage: int = Field(ge=0, le=100)
    modalities: dict[str, Modality]
    findings: list[Finding]
    principal_findings: list[str]
    critical_actions: list[dict]
    model_versions: dict[str, str]
    observed_at: AwareDatetime
    expires_at: AwareDatetime
    rationale: str
    recommendation: str


def band(score):
    return next(label for minimum, label in BANDS if score >= minimum)


def combine(items, sufficient):
    """Strongest concern per common cause. A support signal cannot cancel its group's risk."""
    winners = {}
    for f in items:
        f.points = 0
        old = winners.get(f.group)
        if not old or (f.proposed_points < 0, abs(f.proposed_points)) > (
            old.proposed_points < 0,
            abs(old.proposed_points),
        ):
            winners[f.group] = f
    adverse = [f for f in winners.values() if f.proposed_points < 0]
    if not sufficient and not any(f.proposed_points <= -25 for f in adverse):
        return (
            None,
            "Evidence is too limited for a website score. Check the findings before acting.",
        )
    for f in winners.values():
        f.points = f.proposed_points
    score = 70 + sum(f.points for f in winners.values())
    cap = 100 if sufficient else 49
    if adverse:
        cap = min(cap, 74)
    if any(f.points <= -25 for f in adverse):
        cap = min(cap, 49)
    score = max(0, min(cap, score))
    return (
        score,
        f"Start at 70. Count the strongest finding per cause, with concerns taking priority. The upper limit for these observations is {cap}. This index cannot guarantee safety.",
    )


def unavailable(iid, url, status, stamp):
    pending = status in ("QUEUED", "ANALYZING")
    state = "pending" if pending else "unavailable"
    return Trust(
        assessment_id=iid,
        target=url,
        scope="deep",
        state=state,
        score=None,
        classification="Assessment Pending" if pending else "Assessment Unavailable",
        confidence="Limited",
        coverage=0,
        modalities={
            k: Modality(
                label=v,
                state="not_applicable" if k == "communication" else state,
                detail="No result yet.",
            )
            for k, v in LABELS.items()
        },
        findings=[],
        principal_findings=[],
        critical_actions=[],
        model_versions={},
        observed_at=stamp,
        expires_at=datetime.fromisoformat(stamp) + timedelta(minutes=5),
        rationale="No completed report.",
        recommendation="Wait for the result." if pending else "Try a new investigation.",
    ).model_dump(mode="json")


def text_assessment(input_type, text, assessment_id, now):
    """Create an authoritative abstention contract for unstructured text inputs."""
    import re
    from urllib.parse import urlsplit

    patterns = (
        (
            "pressure",
            r"(?i)(act now|immediately|urgent|suspended|within 24 hours)",
            "Pressure to act quickly",
        ),
        (
            "credentials",
            r"(?i)(verify.{0,20}(account|password)|one[- ]time code|otp|password)",
            "Requests for account or credential details",
        ),
        (
            "payment",
            r"(?i)(wire transfer|gift card|crypto|pay now|payment)",
            "Payment or transfer request",
        ),
        (
            "security_warning",
            r"(?i)(virus detected|security alert|device.{0,15}infected)",
            "Security-warning language",
        ),
    )
    signals = [label for _, pattern, label in patterns if re.search(pattern, text)]
    origins = []
    for raw in re.findall(r"https?://[^\s<>\"']+", text, re.IGNORECASE):
        candidate = raw.rstrip(".,;!?)]")
        try:
            parsed = urlsplit(candidate)
            if (
                parsed.hostname
                and "." in parsed.hostname
                and not parsed.username
                and not parsed.password
            ):
                origin = f"{parsed.scheme.lower()}://{parsed.hostname.lower()}"
                if parsed.port:
                    origin += f":{parsed.port}"
                if origin not in origins:
                    origins.append(origin)
        except ValueError:
            continue
        if len(origins) >= 8:
            break

    expiry = now + timedelta(minutes=5)
    findings = []
    for index, signal in enumerate(signals):
        findings.append(
            Finding(
                id=f"communication-{index}-{signal.lower().replace(' ', '-')}",
                modality="communication",
                source="local_text_rules",
                observation=signal,
                explanation="This language pattern is advisory; it does not identify the sender or verify a URL.",
                group="language",
                direction="context",
                reliability="derived",
                confidence="limited",
                observed_at=now,
                expires_at=expiry,
                verification="rule",
                proposed_points=0,
                points=0,
            )
        )
    modalities = {
        key: Modality(
            label=value,
            state="not_applicable" if key != "communication" else "available",
            detail="No source received.",
        )
        for key, value in LABELS.items()
    }
    modalities["communication"] = Modality(
        label=LABELS["communication"],
        state="available",
        detail=f"{input_type.upper()} text rules completed locally. No content was stored.",
    )
    rationale = (
        "No supervised communication model was used. The text rules identify advisory patterns only."
        if signals
        else "No matching language rules were found. The sender and intent remain unknown."
    )
    return Trust(
        assessment_id=assessment_id,
        input_type=input_type,
        scope="quick",
        target=origins[0] if len(origins) == 1 else f"{input_type}://text",
        state="insufficient",
        score=None,
        classification="Insufficient Evidence",
        confidence="Limited",
        coverage=100 if signals or origins else 25,
        modalities=modalities,
        findings=findings,
        principal_findings=[
            f["observation"] for f in [finding.model_dump() for finding in findings[:3]]
        ],
        critical_actions=[],
        model_versions={},
        observed_at=now,
        expires_at=expiry,
        rationale=rationale,
        recommendation="Verify the sender independently and review any link with a website check.",
    ).model_dump(mode="json")


def file_metadata_assessment(file_name, mime_type, size_bytes, sha256, assessment_id, now):
    """Create an authoritative abstention contract for download metadata only."""
    suffix = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    risky = suffix in {
        ".exe",
        ".msi",
        ".bat",
        ".cmd",
        ".ps1",
        ".vbs",
        ".js",
        ".scr",
        ".pif",
        ".iso",
        ".apk",
        ".dll",
        ".hta",
        ".wsf",
        ".cpl",
    }
    archive = suffix in {".zip", ".rar", ".7z", ".tar", ".gz"}
    expiry = now + timedelta(minutes=5)
    findings = []
    if risky:
        findings.append(
            Finding(
                id="download-executable-metadata",
                modality="download",
                source="file_metadata",
                observation=f"Executable or script metadata: {suffix}",
                explanation="The filename and declared type indicate executable content. File bytes were not scanned.",
                group="software",
                direction="risk",
                reliability="derived",
                confidence="moderate",
                observed_at=now,
                expires_at=expiry,
                verification="metadata",
                proposed_points=0,
                points=0,
            )
        )
    modalities = {
        key: Modality(
            label=value,
            state="available" if key == "download" else "not_applicable",
            detail="Filename, type and size metadata were reviewed."
            if key == "download"
            else "No source received.",
        )
        for key, value in LABELS.items()
    }
    principal = [finding.observation for finding in findings]
    if archive and not findings:
        principal.append("Archive metadata observed")
    if not principal:
        principal.append("No risky executable metadata observed")
    return Trust(
        assessment_id=assessment_id,
        input_type="file",
        scope="quick",
        target="file://metadata",
        state="insufficient",
        score=None,
        classification="Insufficient Evidence",
        confidence="Limited",
        coverage=100 if risky or archive else 25,
        modalities=modalities,
        findings=findings,
        principal_findings=principal,
        critical_actions=[],
        model_versions={},
        observed_at=now,
        expires_at=expiry,
        rationale="File metadata does not establish malicious or benign file contents. No bytes were requested or retained.",
        recommendation="Obtain the file from a trusted source and scan it with independently maintained security tools.",
    ).model_dump(mode="json")


def current(report, now):
    """Project freshness at read time. Preserve original score for historical comparison."""
    trust = report.get("trust")
    if trust and datetime.fromisoformat(trust["expires_at"]) <= now:
        trust.update(
            state="stale",
            classification="Stale Assessment",
            recommendation="Run a new investigation before relying on this result.",
        )
        for item in trust["modalities"].values():
            if item["state"] == "available":
                item["state"] = "stale"
    return report


def fuse(report, scope="deep"):
    url = report["url"]
    now = datetime.fromisoformat(report["created_at"])
    expiry = now + timedelta(minutes=5)
    page = report.get("page_analysis", {})
    domain = report.get("domain_analysis", {})
    tls = domain.get("tls", {})
    final = page.get("final_url") or url
    chain = [url, *page.get("redirect_chain", [])]
    hosts = {normalized_host(x) for x in [*chain, final]}
    intel = lookup(hosts, now)
    report["threat_intelligence"] = intel
    observed = page.get("availability") == "available" and bool(page.get("html_available"))
    source = page.get("source", "collector")
    dns = bool(domain.get("a_records") or domain.get("aaaa_records"))
    visual = report.get("visual_analysis", {})
    identity = report.get("identity_analysis", {})
    models = [r for r in report.get("analyzers", []) if r["analyzer"] in {"multimodal", "url_cnn"}]
    model_state = next(
        (s for s in ("available", "failed", "research") if any(r["status"] == s for r in models)),
        "unavailable",
    )
    checks = {}

    def check(key, condition, detail):
        state = (
            ("available" if condition else "unavailable")
            if isinstance(condition, bool)
            else condition
        )
        checks[key] = Modality(label=LABELS[key], state=state, detail=detail)

    check("url", True, "Origin and hostname only. Private paths are omitted.")
    check(
        "model",
        "research_only" if model_state == "research" else model_state,
        "Only eligible, in-scope predictions can contribute.",
    )
    check(
        "domain",
        "available"
        if dns or domain.get("age_days") is not None
        else "unavailable"
        if domain.get("reason") == "offline_mode"
        else "failed",
        "DNS or registration. "
        + str(domain.get("reason") or "Ownership remains unverified.").replace("_", " "),
    )
    check(
        "transport",
        bool(
            tls.get("available") or tls.get("reason") == "http_transport" or url.startswith("http:")
        ),
        "Scheme and available transport observations. Encryption cannot establish identity.",
    )
    acquisition = page.get("acquisition", {})
    page_state = (
        "available"
        if observed
        else "partial"
        if page.get("availability") == "partial"
        else "failed"
        if acquisition.get("status")
        in {
            "collector_service_unavailable",
            "dns_resolver_unavailable",
            "dns_negative",
            "network_access_restricted",
            "connection_timeout",
            "tls_failure",
            "target_rejected",
            "http_acquisition_failure",
            "parsing_failure",
        }
        else "unavailable"
    )
    page_detail = acquisition.get("message", "Passive public HTML only.")
    check("dom", page_state, page_detail)
    check(
        "visual",
        visual.get("availability") == "available",
        visual.get("reason", "Offline rendering only. No remote assets.").replace("_", " "),
    )
    check("language", page_state, "Limited phrase rules. Context and intent remain uncertain.")
    check(
        "action",
        observed and not page.get("binding_limited", False),
        "Static form bindings and links. Dynamic flows may differ.",
    )
    check(
        "intelligence", intel["state"], "Authorized local snapshots only. No match gives no credit."
    )
    identity_state = identity.get("availability")
    check(
        "identity",
        "available"
        if identity_state == "available"
        else "partial"
        if identity_state == "partial"
        else "failed",
        identity.get(
            "explanation",
            "Limited service catalogue. Provider authorization is unknown.",
        ),
    )
    check("navigation", "redirect_chain" in page, "Only completed, checked HTTP redirects.")
    check("download", page_state, "Link metadata only. File bytes are never fetched.")
    check("communication", "not_applicable", "Website assessment.")
    items = []

    def add(
        key,
        group,
        title,
        why,
        points,
        *,
        src=None,
        quality="observed",
        start=now,
        end=None,
        ref=None,
    ):
        nonlocal expiry
        if end is not None:
            expiry = min(expiry, end)
        items.append(
            Finding(
                id=ref or str(uuid5(NAMESPACE_URL, f"{key}:{src}:{title}")),
                modality=key,
                source=src or source,
                observation=title,
                group=group,
                explanation=why,
                direction="risk" if points < 0 else "support" if points else "context",
                reliability=quality,
                confidence="limited"
                if quality == "reported"
                else "strong"
                if quality == "reviewed"
                else "moderate",
                verification="unverified"
                if quality == "reported"
                else "snapshot"
                if key == "intelligence"
                else "rule",
                observed_at=start,
                expires_at=end or expiry,
                proposed_points=points,
            )
        )

    for e in report["evidence"]:
        category = e["category"]
        if category == "MODEL" and not any(
            r["analyzer"] == e["source"] and r["status"] == "available" for r in models
        ):
            continue
        key, group, points = {
            "URL": ("url", "address", -9 if e["weight"] else 0),
            "DOMAIN": ("transport", "transport", -14),
            "IDENTITY": ("identity", "brand", -32),
            "MODEL": ("model", "address", -25),
            "BEHAVIOR": ("download", "software", -12)
            if e["source"] == "download_analyzer"
            else ("action", "recipient", -32),
        }.get(category, ("domain", "registration", 0))
        # The statistical model overlaps structural features.
        if (
            category == "MODEL"
            and e["source"] == "multimodal"
            and any(
                x["category"] in {"IDENTITY", "BEHAVIOR", "URL", "DOMAIN"} and x["weight"]
                for x in report["evidence"]
            )
        ):
            points = 0
        add(
            key,
            group,
            e["title"],
            e["description"],
            points,
            src=e["source"],
            ref=e["id"],
            quality="derived" if category in {"IDENTITY", "MODEL"} else "observed",
        )
    if tls.get("available"):
        add(
            "transport",
            "transport",
            "Validated TLS connection",
            "The collector checked the certificate chain and hostname. This protects transit only.",
            3,
            src="collector",
        )
    if (
        identity.get("identity_consistency") == "HIGH"
        and identity.get("catalog_source")
        and normalized_host(final) == normalized_host(url)
    ):
        add(
            "identity",
            "brand",
            "Catalogue domain match",
            identity["explanation"],
            14,
            src="identity_engine",
            quality="derived",
        )
    if observed:
        if page.get("mixed_content"):
            add(
                "dom",
                "transport",
                "Insecure resource references",
                "The HTTPS page refers to HTTP resources. Browser loading was not tested.",
                -10,
            )
        if page.get("meta_refresh"):
            add(
                "dom",
                "navigation",
                "Automatic refresh instruction",
                "A page-level refresh may change the destination outside the observed HTTP chain.",
                -7,
            )
        if page.get("hidden_frames") or page.get("misleading_links"):
            add(
                "dom",
                "concealment",
                "Hidden frame or conflicting link label",
                "A hidden frame or displayed web address differs from the visible navigation flow.",
                -9,
            )
        patterns = report.get("deceptive_claim_analysis", {}).get("pressure_patterns", [])
        if patterns:
            add(
                "language",
                "pressure",
                "Pressure or solicitation language",
                ", ".join(patterns),
                -15 if len(patterns) > 1 else -7,
                quality="derived",
            )
        sensitive = [
            f
            for f in page.get("form_bindings", [])
            if {"password", "otp", "card", "banking"}.intersection(f["fields"])
        ]
        if (
            sensitive
            and not page.get("binding_limited")
            and all(f["destination"] == final and final.startswith("https://") for f in sensitive)
        ):
            add(
                "action",
                "recipient",
                "Same-origin sensitive forms",
                "All observed sensitive forms target this HTTPS origin. Their purpose is unverified.",
                5,
            )
        download = report.get("download_safety", {})
        if download.get("misleading_name") or download.get("mime_conflict"):
            add(
                "download",
                "software",
                "Conflicting download metadata",
                "A file extension conflicts with its label or declared type. File contents are unknown.",
                -19,
            )
        elif download.get("has_download") and not download["is_executable_or_script"]:
            add("download", "software", "Archive link", download["explanation"], 0)
    if report.get("campaign_similarity", {}).get("has_related_campaign"):
        add(
            "domain",
            "recipient",
            "Reused external form endpoint",
            "An unrelated password destination recurs in your history. Common ownership is unknown.",
            -34,
            src="owner_history",
            quality="derived",
        )
    if any(
        a.startswith("https:") and b.startswith("http:")
        for a, b in zip(chain, chain[1:], strict=False)
    ):
        add(
            "navigation",
            "transport",
            "HTTPS downgrade",
            "A redirect moved from HTTPS to HTTP.",
            -20,
            src="collector",
        )
    if len({registrable_domain(h) for h in hosts}) > 1:
        add(
            "navigation",
            "navigation",
            "Cross-site navigation",
            "The redirect chain changes registrable domain. Verify the final recipient.",
            -9,
            src="collector",
        )
    for brand in visual.get("ocr", {}).get("observed_brand_terms", []):
        from ..identity.analyzer import CATALOG_SOURCES, KNOWN_SERVICES

        if any(
            s["brand"] in CATALOG_SOURCES
            and brand in s["keywords"]
            and not any(
                normalized_host(final) == d or normalized_host(final).endswith("." + d)
                for d in s["official_domains"]
            )
            for s in KNOWN_SERVICES
        ):
            add(
                "visual",
                "brand",
                "Visual brand reference outside catalogue",
                "OCR detected a brand term outside its listed domains. Mentions can be legitimate.",
                -5,
                src="offline_ocr",
                quality="derived",
            )
            break
    for row in intel["sources"]:
        if row["matched"]:
            start, end = (datetime.fromisoformat(row[k]) for k in ("observed_at", "expires_at"))
            reviewed = row["quality"] == "reviewed"
            points = -48 if reviewed else -13
            if now - start > (end - start) * 0.75:
                points = round(points * 0.75)
            add(
                "intelligence",
                "listing",
                "Listed destination",
                "A hostname in this navigation matched a current local snapshot. Verify independently.",
                points,
                src=row["source"],
                quality="reviewed" if reviewed else "reported",
                start=start,
                end=end,
            )
    critical = []
    for a in report.get("aegis", {}).get("assessments", []):
        if a["outcome"] == "strong_warning":
            critical.append(a)
        if (
            a["action"] != "view"
            and a["outcome"] in ("strong_warning", "review")
            and a["action"] != "download"
        ):
            insecure = (a.get("destination") or "").startswith("http:")
            if a["sensitivity"] == "sensitive" and (insecure or a["relationship"] == "unrelated"):
                add(
                    "action",
                    "recipient",
                    "Check the sensitive form recipient",
                    a["explanation"],
                    -39 if insecure else -26,
                    quality="derived",
                )
    items = list(
        {f.id: f for f in sorted(items, key=lambda f: f.proposed_points, reverse=True)}.values()
    )
    support = (
        observed
        and dns
        and checks["transport"].state == "available"
        and not page.get("binding_limited")
        and not any(r["status"] in {"failed", "unavailable"} for r in models)
    )
    score, why = combine(items, support)
    items.sort(key=lambda f: (f.proposed_points >= 0, -abs(f.points), -abs(f.proposed_points)))
    relevant = [m for m in checks.values() if m.state != "not_applicable"]
    coverage = round(100 * sum(m.state == "available" for m in relevant) / len(relevant))
    confidence = (
        "Limited"
        if score is None or not support
        else "Strong"
        if coverage >= 90 and identity.get("catalog_source")
        else "Moderate"
    )
    recommendation = (
        critical[0]["guidance"]
        if critical
        else (
            "Pause and verify the destination independently before sharing information."
            if any(f.proposed_points < 0 for f in items)
            else "Request a deep investigation before sharing sensitive details."
            if scope == "quick"
            else "Verify the recipient independently. Unobserved actions may still pose risks."
        )
    )
    for f in items:
        f.expires_at = min(f.expires_at, expiry)
    return Trust(
        assessment_id=report["id"],
        scope=scope,
        target=url,
        observed_at=now,
        expires_at=expiry,
        state="assessed" if score is not None else "insufficient",
        score=score,
        classification=band(score) if score is not None else "Insufficient Evidence",
        confidence=confidence,
        coverage=coverage,
        modalities=checks,
        findings=items,
        principal_findings=[f.observation for f in items[:3]],
        critical_actions=critical,
        model_versions={
            r["analyzer"]: r["version"] for r in models if r["status"] in {"available", "research"}
        },
        rationale=why,
        recommendation=recommendation,
    ).model_dump(mode="json")
