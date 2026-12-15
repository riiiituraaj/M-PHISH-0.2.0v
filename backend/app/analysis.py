"""Versioned evidence fusion; collection availability is independent from severity."""

import ipaddress
import re
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

from .core.network import parse_target, redact_url
from .services.campaign.analyzer import analyze_campaign_similarity
from .services.context.engine import build_relationships
from .services.domain.analyzer import analyze as analyze_domain
from .services.domain.rdap import CachedRegistration
from .services.ml.registry import Run, elapsed, infer
from .services.ml.registry import select_warning_model as select_warning_model
from .services.observations import page_available, registrable_domain
from .services.risk.engine import assess
from .services.trust.engine import compute_authenticity, compute_digital_trust_profile
from .services.trust.fusion import fuse
from .services.webpage.analyzer import analyze_sync, parse_html, unavailable

NEW_DOMAIN_DAYS = 30
rdap = CachedRegistration()


def now():
    return datetime.now(UTC).isoformat()


def ev(category, title, description, source, confidence, severity, weight):
    return {
        "id": str(uuid5(NAMESPACE_URL, source + ":" + category + ":" + title)),
        "category": category,
        "title": title,
        "description": description,
        "source": source,
        "confidence": confidence,
        "severity": severity,
        "weight": weight,
        "created_at": now(),
        "observed_at": now(),
        "availability": "available",
        "reliability": "client_reported" if source == "client_reported" else "observed",
        "rule_version": "evidence-policy-v2",
        "redacted_value": None,
        "contribution": {"scale": "rule_weight", "value": weight},
    }


def analyze_url(url):
    parsed, host = parse_target(url)
    try:
        ipaddress.ip_address(host)
        ip_host = True
    except ValueError:
        ip_host = False
    features = {
        "url_length": len(url),
        "hostname_length": len(host),
        "path_length": len(parsed.path),
        "query_length": len(parsed.query),
        "subdomain_count": max(0, len(host.split(".")) - len(registrable_domain(host).split("."))),
        "dot_count": host.count("."),
        "hyphen_count": host.count("-"),
        "special_character_count": len(re.findall(r"[^a-zA-Z0-9./?=_-]", url)),
        "percent_encoded": "%" in url,
        "ip_based_url": ip_host,
        "unusual_port": False,
        "https": parsed.scheme == "https",
        "suspicious_keywords": [
            w
            for w in (
                "login",
                "verify",
                "secure",
                "account",
                "password",
                "wallet",
                "banking",
                "signin",
            )
            if w in host
        ],
    }
    evidence = []
    if ip_host:
        evidence.append(
            ev(
                "URL",
                "IP-based address",
                "This address uses an IP rather than a domain. This is not proof of phishing.",
                "url_analyzer",
                0.95,
                "MEDIUM",
                12,
            )
        )
    if len(features["suspicious_keywords"]) >= 2:
        evidence.append(
            ev(
                "URL",
                "Authentication terms in hostname",
                "Multiple authentication terms warrant checking the intended destination.",
                "url_analyzer",
                0.7,
                "MEDIUM",
                9,
            )
        )
    if parsed.scheme != "https":
        evidence.append(
            ev(
                "DOMAIN",
                "Unencrypted connection",
                "HTTP does not protect data in transit; HTTPS alone would not prove legitimacy.",
                "url_analyzer",
                1.0,
                "MEDIUM",
                12,
            )
        )
    import math
    from collections import Counter

    from .services.identity.analyzer import KNOWN_SERVICES
    from .services.observations import host_matches

    try:
        decoded = host.encode("ascii").decode("idna").casefold()
    except UnicodeError:
        decoded = host
    skeleton = decoded.translate(str.maketrans("аеорсхуіӏοα", "aeopcxyiloa"))
    features.update(
        idn="xn--" in host,
        shortener=host in {"bit.ly", "t.co", "tinyurl.com", "is.gd", "goo.gl"},
        hostname_entropy=round(
            -sum(n / len(host) * math.log2(n / len(host)) for n in Counter(host).values()), 3
        ),
        complex_host=len(host) > 65 or features["subdomain_count"] >= 4 or host.count("-") >= 5,
    )
    lookalike = any(
        any(len(k) >= 5 and k in skeleton for k in s["keywords"])
        and not any(host_matches(host, d) for d in s["official_domains"])
        for s in KNOWN_SERVICES
    )
    for condition, title, why, weight in (
        (
            features["idn"],
            "Internationalized hostname",
            "Check the spelling. International characters are commonly legitimate.",
            0,
        ),
        (
            lookalike,
            "Possible brand lookalike",
            "A brand or similar characters appear outside a listed domain. Check the spelling independently.",
            8,
        ),
        (
            features["shortener"],
            "Short link service",
            "The original destination may be hidden. The private path is omitted.",
            0,
        ),
        (
            features["complex_host"],
            "Complex hostname",
            "Many labels, separators or a long name can obscure the registered domain.",
            6,
        ),
    ):
        if condition:
            evidence.append(
                ev("URL", title, why, "url_analyzer", 0.6, "MEDIUM" if weight else "INFO", weight)
            )
    return features, evidence


def quick_check(url):
    url = redact_url(url)
    features, evidence = analyze_url(url)
    warning = bool(evidence)
    result = {
        "id": str(uuid4()),
        "created_at": now(),
        "evidence": evidence,
        "status": "complete",
        "url": url,
        "hostname": urlsplit(url).hostname,
        "tier": "MEDIUM" if warning else "UNKNOWN",
        "deep_required": warning,
        "top_reasons": [e["title"] for e in evidence[:3]],
        "features": features,
        "assessment_state": "INSUFFICIENT_EVIDENCE",
        "summary": "URL-only checks cannot establish page safety.",
    }

    trust = fuse(result, "quick")
    result.update(
        trust=trust,
        score=trust["score"],
        assessment_state=trust["state"].upper()
        if trust["score"] is not None
        else "INSUFFICIENT_EVIDENCE",
        deep_required=warning or bool(trust["findings"]),
        summary=trust["classification"],
    )
    return result


def build_report(
    url,
    investigation_id=None,
    context=None,
    *,
    fixture_html=None,
    remote=True,
    owner_id=None,
    recent_reports=None,
):
    url = redact_url(url)
    context = context or {}
    started = time.perf_counter()
    features, evidence = analyze_url(url)
    runs = [
        Run(
            analyzer="url_analyzer",
            version="2",
            scope="origin",
            status="available",
            duration_ms=elapsed(started),
            evidence_ids=[e["id"] for e in evidence],
            limitations=["Only the origin was checked."],
        )
    ]
    started = time.perf_counter()
    domain_started = time.perf_counter()
    domain = analyze_domain(url, allow_network=remote and fixture_html is None)
    dns_available = domain.get("availability") == "available" and bool(
        domain.get("a_records") or domain.get("aaaa_records")
    )
    runs.append(
        Run(
            analyzer="domain_dns",
            version="1",
            scope="hostname address records",
            status="available" if dns_available else "unavailable",
            duration_ms=elapsed(domain_started),
            evidence_ids=[],
            limitations=[
                "DNS answers establish address resolution, not ownership or site safety."
            ],
        )
    )
    page = (
        analyze_sync(url, visual_consent=context.get("visual_consent", False))
        if remote
        else unavailable("not_requested")
    )
    visual = page.pop(
        "visual_analysis",
        {
            "availability": "unavailable",
            "reason": "collector_unavailable"
            if context.get("visual_consent")
            else "consent_absent",
        },
    )
    raw_html = page.pop("raw_html", "")
    collected_domain = page.pop("domain_analysis", None)
    if collected_domain:
        if domain.get("availability") == "available":
            domain["collector_addresses"] = (
                collected_domain.get("a_records", [])
                + collected_domain.get("aaaa_records", [])
            )
            domain["tls"] = collected_domain.get("tls", domain.get("tls"))
        else:
            domain = collected_domain
    if remote and fixture_html is None:
        registration = domain.get("registration") or {}
        if registration.get("availability") != "available":
            registration = rdap.lookup(urlsplit(page.get("final_url") or url).hostname)
        domain["registration"] = registration
        age = registration.get("age_days")
        if registration.get("availability") == "available" and isinstance(age, int):
            domain["age_days"] = age
            if age < NEW_DOMAIN_DAYS:
                evidence.append(
                    ev(
                        "CONTEXT",
                        "Recently registered domain",
                        "A recent registration alone does not establish who operates this site.",
                        "registration",
                        None,
                        "INFO",
                        0,
                    )
                )
    if fixture_html is not None:
        raw_html = fixture_html[:1_000_000]
        page = parse_html(url, raw_html, "fixture")
    observation = context.get("observations")
    client_page = None
    if observation and observation.get("consent"):
        # Values, HTML, page text and free-form arbitrary fields are not accepted.
        client_page = {
            k: observation[k]
            for k in (
                "fields",
                "form_actions",
                "password_inputs",
                "forms",
                "frame_coverage",
            )
            if k in observation
        }
        client_page.update(availability="partial", available=True, source="client_reported")
        # Aggregate client categories cannot associate a particular field with a form.
        client_page["form_action_url"] = None
        if not page_available(page):
            client_page["acquisition"] = page.get("acquisition")
            client_page["collection_reason"] = page.get("reason")
            page = client_page
        else:
            page["client_observations"] = client_page
    runs.append(
        Run(
            analyzer="observations",
            version="2",
            scope=page.get("source") or "origin",
            duration_ms=elapsed(started),
            status="available"
            if page.get("availability") == "available"
            else "partial"
            if page_available(page)
            else "unavailable",
            limitations=["Page observations do not cover dynamic behavior."]
            if page_available(page)
            else ["No page observations."],
        )
    )
    started = time.perf_counter()
    observed_origin = page.get("final_url") or url
    from .services.claims.analyzer import DeceptiveClaimAnalysis
    from .services.download.analyzer import DownloadSafetyAssessment
    from .services.identity.analyzer import IdentityAnalysis
    from .services.privacy.analyzer import PrivacyAssessment
    from .services.synthetic.analyzer import SyntheticWebAnalysis
    from .services.webpage.analyzer import derive

    derived = page.pop("_derived", None) or derive(observed_origin, page, raw_html)
    identity = IdentityAnalysis(**derived["identity"])
    page.pop("title", None)
    page["destination_relationship"] = identity.destination_relationship
    if page.get("password_inputs") and identity.destination_relationship == "unrelated":
        evidence.append(
            ev(
                "BEHAVIOR",
                "Sign-in details go to another website",
                "This page appears to send login information to a different website. A service provider may be involved. Verify the recipient before signing in.",
                page.get("source", "webpage_analyzer"),
                0.9,
                "HIGH",
                25,
            )
        )
    if identity.is_impersonation_suspected:
        evidence.append(
            ev(
                "IDENTITY",
                "Authentication branding and destination mismatch",
                identity.explanation,
                "identity_engine",
                0.85,
                "HIGH",
                25,
            )
        )
    privacy = PrivacyAssessment(**derived["privacy"])
    synthetic = SyntheticWebAnalysis(**derived["synthetic"])
    claims = DeceptiveClaimAnalysis(**derived["claims"])
    identity_context = context | {
        "brand_name_mismatch": identity.is_impersonation_suspected
        if page_available(page)
        else None,
        "claimed_org_unverified": identity.identity_consistency == "LOW"
        if page_available(page)
        else None,
    }
    runs.append(
        Run(
            analyzer="page_context",
            version="2",
            scope="identity, fields and claims",
            status="partial" if page_available(page) else "unavailable",
            duration_ms=elapsed(started),
            evidence_ids=[e["id"] for e in evidence if e["source"] != "url_analyzer"],
            limitations=["Website ownership remains unverified."],
        )
    )
    linear, cnn, prediction, model_runs = infer(
        urlsplit(url).hostname, features, domain, page, identity_context
    )
    page.pop("_cnn_counts", None)
    runs.extend(model_runs)
    model_gap = any(r.status in {"failed", "unavailable"} for r in model_runs)
    warning = prediction.is_phishing is True
    if warning:
        selected_run = model_runs[1 if prediction is cnn else 0]
        title = (
            "Hostname pattern warrants review"
            if prediction is cnn
            else "Observed patterns warrant review"
        )
        finding = ev(
            "MODEL",
            title,
            "A model flagged a pattern in the address."
            if prediction is cnn
            else "A model flagged a combination of observed patterns.",
            selected_run.analyzer,
            None,
            "HIGH",
            0,
        )
        finding.update(
            reliability="model_derived",
            rule_version="fusion-1",
            contribution={"scale": "warning_floor", "value": 50},
        )
        selected_run.evidence_ids.append(finding["id"])
        evidence.append(finding)
    started = time.perf_counter()
    authenticity = compute_authenticity(
        identity.identity_consistency, domain, page, asdict(synthetic)
    )
    profile = compute_digital_trust_profile(
        features,
        domain,
        page,
        authenticity,
        privacy.privacy_risk_score,
        prediction.calibrated_probability,
        evidence,
        model_threshold=prediction.threshold,
    )
    download = DownloadSafetyAssessment(**derived["download"])
    if download.has_download and download.is_executable_or_script:
        evidence.append(
            ev(
                "BEHAVIOR",
                "Executable or script link observed",
                download.explanation,
                "download_analyzer",
                0.9,
                "HIGH",
                22,
            )
        )
    runs.append(
        Run(
            analyzer="download_analyzer",
            version="2",
            scope="linked files",
            status="partial" if page_available(page) else "unavailable",
            duration_ms=elapsed(started),
            evidence_ids=[e["id"] for e in evidence if e["source"] == "download_analyzer"],
            limitations=["File contents were not inspected."],
        )
    )
    started = time.perf_counter()
    coverage = (
        1
        + int(bool(domain.get("a_records") or domain.get("aaaa_records")))
        + int(
            bool(
                domain.get("tls", {}).get("available")
                or domain.get("tls", {}).get("reason") == "http_transport"
            )
        )
        + int(page.get("availability") == "available")
    ) / 4
    assessment = assess(
        evidence,
        prediction.calibrated_probability,
        None if model_gap else coverage,
        model_threshold=prediction.threshold,
    )
    if warning:
        assessment.decision_evidence_ids.append(finding["id"])
        assessment.top_factors.append(title)
        assessment.attribution["MODEL_FLOOR_INCREMENT"] = assessment.ml_contribution
    profile.coverage = coverage
    if assessment.level in ("HIGH", "CRITICAL") and profile.trust_state not in (
        "HIGH_RISK",
        "STOP",
    ):
        profile.trust_state = "HIGH_RISK"
        profile.state_reason = (
            "Completed checks found a concern. Review the evidence before continuing."
        )
    profile.decision_evidence_ids = assessment.decision_evidence_ids
    if assessment.level in ("HIGH", "CRITICAL"):
        summary = "Observed warning signs warrant pausing this interaction."
        why = "; ".join(assessment.top_factors)
        action = "Verify the destination independently before submitting sensitive data or downloading files."
    elif coverage < 1 or model_gap:
        summary = "Insufficient evidence to assess this page fully."
        why = (
            "Some observations are unavailable or limited. Missing checks do not establish safety."
        )
        action = "Check the address and intended recipient before sharing sensitive information."
    else:
        summary = "No significant risk observed in the checks completed."
        why = "These checks cannot establish the site owner, intent, or all dynamic behavior."
        action = "Continue to check recipients before sharing sensitive information."
    created = now()
    page["observed_at"] = created
    from .services.context.aegis import evaluate

    aegis = evaluate(
        url,
        page,
        asdict(identity),
        asdict(download),
        evidence,
        created,
        coverage,
        research_cnn=model_runs[1].status == "research",
        model_gap=model_gap,
    )
    runs.append(
        Run(
            analyzer="fusion",
            version="fusion-1",
            scope="action-1",
            status="available" if coverage == 1 and not model_gap else "partial",
            duration_ms=elapsed(started),
            evidence_ids=assessment.decision_evidence_ids,
            limitations=["One shared model warning floor. Coverage measures observations only."],
        )
    )
    if assessment.level not in ("HIGH", "CRITICAL") and any(
        a["outcome"] in ("review", "strong_warning") for a in aegis["assessments"][1:]
    ):
        summary = "Review this action before continuing."
        concern = next(
            a for a in aegis["assessments"][1:] if a["outcome"] in ("review", "strong_warning")
        )
        why, action = concern["explanation"], concern["guidance"]
        profile.trust_state = "CAUTION"
        profile.state_reason = why
    limitations = [
        "Advisory assessment, not a safety guarantee or malware scan.",
        "Target paths, query strings and fragments are omitted for privacy; only the origin is inspected.",
        "Client observations are unverified. No entered field values are collected.",
        "Detection performance has not been independently validated.",
    ]
    if model_gap:
        limitations.append("An automated prediction was unavailable for this check.")
        if profile.trust_state == "NO_SIGNIFICANT_RISK_OBSERVED":
            profile.trust_state = "UNKNOWN"
            profile.state_reason = limitations[-1]
            profile.overall_trust = None
    from .services.ai.grounded import explain

    ai = explain(
        evidence,
        {
            "provider": "fallback",
            "summary": summary,
            "recommended_action": action,
            "what_happened": summary,
            "why_it_matters": why,
            "what_to_do": action,
            "uncertainty": limitations[0],
        },
        consent=context.get("_ai_enabled", False),
    )
    public_context = {k: v for k, v in context.items() if not k.startswith("_")}
    report = {
        "id": investigation_id or str(uuid4()),
        "contract_version": "2.0",
        "policy_version": "evidence-policy-v2",
        "url": url,
        "hostname": urlsplit(url).hostname,
        "status": "COMPLETED",
        "risk_score": assessment.score,
        "risk_attribution": assessment.attribution,
        "aegis": aegis,
        "classification": assessment.level,
        "confidence": assessment.confidence,
        "confidence_semantics": assessment.confidence_semantics,
        "top_factors": assessment.top_factors,
        "assessment_state": "INSUFFICIENT_EVIDENCE" if coverage < 1 or model_gap else "ASSESSED",
        "coverage": {
            "fraction": coverage,
            "url": "available",
            "domain": domain.get("availability", "unavailable"),
            "page": page.get("availability", "unavailable"),
        },
        "summary": summary,
        "recommendation": action,
        "what_happened": summary,
        "why_it_matters": why,
        "what_to_do": action,
        "ai_report": ai,
        "evidence": evidence,
        "decision_evidence_ids": assessment.decision_evidence_ids,
        "features": features,
        "domain_analysis": domain,
        "page_analysis": page,
        "events": [
            {
                "event_type": "Assessment completed",
                "message": summary,
                "timestamp": created,
            },
            {
                "event_type": "Observation coverage",
                "message": f"Page: {page.get('availability')}; domain: {domain.get('availability')}",
                "timestamp": created,
            },
        ],
        "context_graph": build_relationships(urlsplit(url).hostname or "", page, public_context),
        "context": public_context,
        "created_at": created,
        "completed_at": created,
        "expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
        "digital_trust_profile": asdict(profile),
        "website_authenticity": asdict(authenticity),
        "identity_analysis": asdict(identity),
        "privacy_assessment": asdict(privacy),
        "synthetic_web_analysis": asdict(synthetic),
        "deceptive_claim_analysis": asdict(claims),
        "download_safety": asdict(download),
        "campaign_similarity": asdict(
            analyze_campaign_similarity(
                url, page, features, recent_reports or [], owner_id=owner_id
            )
        ),
        "ml_prediction": asdict(linear),
        "url_cnn_prediction": asdict(cnn),
        "analyzers": [r.model_dump(mode="json") for r in runs],
        "safe_route": identity.safe_route,
        "limitations": limitations,
        "visual_analysis": visual,
        "trust_before_you_act": {
            "requires_intervention": assessment.level in ("HIGH", "CRITICAL"),
            "banner_title": "Review this interaction",
            "banner_message": summary,
            "recommended_action": action,
            "safe_route": identity.safe_route,
        },
    }

    trust = fuse(report)
    report.update(
        trust=trust,
        expires_at=trust["expires_at"],
        recommendation=trust["recommendation"],
        what_to_do=trust["recommendation"],
    )
    report["digital_trust_profile"].update(
        overall_trust=trust["score"], policy_version=trust["methodology"]
    )
    if trust["score"] is not None:
        report["assessment_state"] = "ASSESSED"
        report["summary"] = trust["classification"]
    if trust["critical_actions"]:
        report["summary"] = "Review this action before continuing."
    report["trust_before_you_act"].update(
        banner_message=report["summary"], recommended_action=trust["recommendation"]
    )
    report["events"].append(
        {
            "event_type": "M-PHISH Trust Score",
            "message": trust["classification"] + " · " + trust["methodology"],
            "timestamp": created,
        }
    )
    return report
