"""Passive HTML observations from an isolated collector, never an API browser."""

import hashlib
import os
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from ...core.network import redact_url, resolve_public
from ..ml.page_features import PageMeasurements
from ..observations import destination_relationship


def _safe_host(value):
    try:
        resolve_public(value)
        return True
    except (ValueError, OSError):
        return False


class PageParser(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url, self.forms, self.passwords = url, 0, 0
        self.actions, self.fields, self.title = [], [], ""
        self.measurements = PageMeasurements()
        self.endpoint_fingerprints = {}
        self.bindings = []
        self.active_form = None
        self.ambiguous = False
        self.in_title = False
        self.ignore = 0
        self.visible = []
        self.anchor = None
        self.stats = {
            "hidden_inputs": 0,
            "hidden_frames": 0,
            "external_scripts": 0,
            "meta_refresh": False,
            "mixed_content": 0,
            "misleading_links": 0,
            "controls": 0,
        }

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        self.measurements.observe(tag, attr)
        if tag in ("script", "style", "textarea", "template", "select"):
            self.ignore += 1
        if tag in ("input", "select", "textarea") or "contenteditable" in attr:
            self.stats["controls"] += 1
        if tag == "input" and str(attr.get("type")).lower() == "hidden":
            self.stats["hidden_inputs"] += 1
        if tag == "iframe" and (
            "hidden" in attr
            or attr.get("width") == "0"
            or "display:none" in str(attr.get("style")).lower().replace(" ", "")
        ):
            self.stats["hidden_frames"] += 1
        if tag == "meta" and str(attr.get("http-equiv")).lower() == "refresh":
            self.stats["meta_refresh"] = True
        try:
            if tag in ("iframe", "img", "script", "link"):
                target = urljoin(self.url, attr.get("src") or attr.get("href") or "")
                if self.url.startswith("https:") and target.startswith("http:"):
                    self.stats["mixed_content"] += 1
                if tag == "script" and urlsplit(target).netloc != urlsplit(self.url).netloc:
                    self.stats["external_scripts"] += 1
            if tag == "a":
                self.anchor = urlsplit(urljoin(self.url, attr.get("href") or "")).hostname
        except ValueError:
            self.anchor = None
        if tag == "title":
            self.in_title = True
        if tag == "base" and "href" in attr:
            self.ambiguous = True
        if tag == "form":
            if self.active_form is not None:
                self.ambiguous = True
            self.active_form = None
            self.forms += 1
            if self.forms <= 12:
                self.active_form = {"destination": None, "fields": []}
                self.bindings.append(self.active_form)
                try:
                    full = urljoin(self.url, attr.get("action") or self.url)
                    if urlsplit(full).path not in ("", "/"):
                        self.endpoint_fingerprints[redact_url(full)] = hashlib.sha256(
                            (redact_url(full) + urlsplit(full).path).encode()
                        ).hexdigest()
                    self.active_form["destination"] = redact_url(full)
                    self.actions.append(redact_url(full))
                except ValueError:
                    pass
        if tag in {"button", "input"} and "formaction" in attr:
            self.ambiguous = True
        if tag == "input":
            kind = str(attr.get("type", "")).lower()
            self.passwords += int(kind == "password")
            category = {"password": "password", "email": "email", "tel": "phone"}.get(kind)
            hint = str(attr.get("autocomplete", "")).lower()
            if kind != "hidden" and str(attr.get("name")).lower() in (
                "bank_account",
                "routing",
                "upi",
                "ifsc",
            ):
                category = "banking"
            if hint.startswith("cc-"):
                category = "card"
            if hint == "one-time-code":
                category = "otp"
            if (
                category
                and self.active_form is not None
                and "form" not in attr
                and category not in self.active_form["fields"]
            ):
                self.active_form["fields"].append(category)
            if category and category not in self.fields:
                self.fields.append(category)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "textarea", "template", "select"):
            self.ignore = max(0, self.ignore - 1)
        if tag == "a":
            self.anchor = None
        if tag == "form":
            self.active_form = None
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.ignore:
            return
        if len(self.visible) < 5000:
            self.visible.append(data[:4096])
        if self.anchor and data.strip().startswith(("https://", "http://")):
            try:
                shown = urlsplit(data.strip()).hostname
                if shown and shown != self.anchor:
                    self.stats["misleading_links"] += 1
            except ValueError:
                pass
        if self.in_title:
            self.title = (self.title + data)[:200]


def parse_html(url, html, source="isolated_collector"):
    parser = PageParser(url)
    parser.feed(html[:1_000_000])
    if parser.ambiguous:
        for form in parser.bindings:
            form["destination"] = None
    sensitive = [
        f["destination"] for f in parser.bindings if "password" in f["fields"] and f["destination"]
    ]
    actions = (
        sensitive
        if parser.passwords
        else [f["destination"] for f in parser.bindings if f["destination"]]
    )
    relations = [destination_relationship(url, action) for action in actions]
    relation = (
        "unrelated" if "unrelated" in relations else (relations[0] if relations else "unknown")
    )
    result = {
        **parser.stats,
        "available": True,
        "availability": "available",
        "source": source,
        "html_available": bool(html.strip()),
        "_cnn_counts": parser.measurements.counts if html.strip() else None,
        "title": parser.title or "Untitled",
        "forms": parser.forms,
        "password_inputs": parser.passwords,
        "fields": parser.fields,
        "form_bindings": parser.bindings,
        "binding_limited": parser.ambiguous or parser.forms > 12,
        "endpoint_fingerprints": parser.endpoint_fingerprints,
        "form_actions": [] if parser.ambiguous else parser.actions,
        "form_action_url": next(
            (a for a in actions if destination_relationship(url, a) == "unrelated"),
            actions[0] if actions else None,
        ),
        "destination_relationship": relation,
        "external_form_action": relation == "unrelated",
        "login_like": parser.passwords > 0,
        "redirect_count": 0,
        "screenshot": None,
        "limitations": [
            "Passive HTML only; JavaScript behavior and authenticated pages are not inspected."
        ],
    }

    result["_derived"] = derive(url, result, html, " ".join(parser.visible)[:250000])
    result.pop("title", None)
    return result


def derive(url, page, html, text=""):
    """Run inside the collector. Only categories, origins and bounded metadata leave it."""
    from dataclasses import asdict

    from ..claims.analyzer import analyze_deceptive_claims
    from ..download.analyzer import analyze_download
    from ..identity.analyzer import analyze_identity
    from ..privacy.analyzer import analyze_privacy
    from ..synthetic.analyzer import analyze_synthetic_content

    identity = analyze_identity(url, page, html)
    return {
        "identity": asdict(identity),
        "privacy": asdict(analyze_privacy(html, page)),
        "claims": asdict(analyze_deceptive_claims(url, page, text)),
        "synthetic": asdict(analyze_synthetic_content(text, page)),
        "download": asdict(analyze_download(url, page, html)),
    }


ACQUISITION_MESSAGES = {
    "collector_service_unavailable": "The collector service could not be reached.",
    "offline_mode": "Page acquisition is disabled in offline mode.",
    "dns_resolver_unavailable": "The collector's DNS resolver is temporarily unavailable.",
    "dns_negative": "The configured resolver returned a name-not-found response.",
    "network_access_restricted": "The live collection network policy denied this request.",
    "connection_timeout": "The target did not respond within the collection time limit.",
    "tls_failure": "A secure connection could not be validated.",
    "target_rejected": "The destination was rejected by the public-network safety policy.",
    "http_acquisition_failure": "The target returned an HTTP response that could not be acquired.",
    "parsing_failure": "The acquired response could not be safely parsed.",
    "partial_evidence": "Only partial page evidence was acquired.",
    "successful_evidence_acquisition": "Page evidence was acquired successfully.",
}


def acquisition(status, stage, *, detail=None):
    result = {
        "status": status,
        "stage": stage,
        "message": ACQUISITION_MESSAGES.get(status, "Page acquisition did not complete."),
    }
    if detail:
        result["detail"] = detail
    return result


def unavailable(reason="disabled_provider", *, status=None, stage="collection", detail=None):
    status = status or (
        reason if reason in ACQUISITION_MESSAGES else "collector_service_unavailable"
    )
    return {
        "available": False,
        "availability": "unavailable",
        "reason": reason,
        "acquisition": acquisition(status, stage, detail=detail),
        "title": "Unavailable",
        "forms": None,
        "password_inputs": None,
        "screenshot": None,
        "html_available": False,
    }


def analyze_sync(url, timeout_seconds=20, max_redirects=5, max_requests=100, visual_consent=False):
    endpoint = os.getenv("CRAWLER_URL")
    if not endpoint:
        mode = os.getenv("COLLECTION_MODE", "offline").lower()
        status = "offline_mode" if mode == "offline" else "collector_service_unavailable"
        return unavailable(status, stage="configuration")
    try:
        with httpx.Client(timeout=min(timeout_seconds, 20), trust_env=False) as client:  # noqa: SIM117 -- close response before JSON parsing
            with client.stream(
                "POST",
                endpoint.rstrip("/") + "/inspect",
                json={"url": url, "visual_consent": visual_consent},
            ) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 2_000_000:
                        return unavailable(
                            "response_size_limit",
                            status="parsing_failure",
                            stage="collector_response",
                        )
        import json

        result = json.loads(body)
        if not isinstance(result, dict):
            return unavailable("invalid_collector_response", status="parsing_failure")
        if "acquisition" not in result:
            reason = result.get("reason")
            status = reason if reason in ACQUISITION_MESSAGES else (
                "partial_evidence"
                if result.get("availability") == "partial"
                else "successful_evidence_acquisition"
                if result.get("availability") == "available"
                else "collector_service_unavailable"
            )
            result["acquisition"] = acquisition(status, "collector_response")
        return result
    except httpx.TimeoutException:
        return unavailable("connection_timeout", stage="collector_request")
    except httpx.HTTPStatusError as error:
        status = (
            "collector_service_unavailable"
            if error.response.status_code >= 500
            else "http_acquisition_failure"
        )
        return unavailable(status, stage="collector_response")
    except httpx.HTTPError:
        return unavailable("collector_service_unavailable", stage="collector_request")
    except (ValueError, UnicodeDecodeError):
        return unavailable("invalid_collector_response", status="parsing_failure")
