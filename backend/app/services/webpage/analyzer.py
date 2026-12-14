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

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        self.measurements.observe(tag, attr)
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
        if tag == "form":
            self.active_form = None
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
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
    return {
        "available": True,
        "availability": "available",
        "source": source,
        "html_available": True,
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


def unavailable(reason="disabled_provider"):
    return {
        "available": False,
        "availability": "unavailable",
        "reason": reason,
        "title": "Unavailable",
        "forms": None,
        "password_inputs": None,
        "screenshot": None,
        "html_available": False,
    }


def analyze_sync(url, timeout_seconds=20, max_redirects=5, max_requests=100, visual_consent=False):
    endpoint = os.getenv("CRAWLER_URL")
    if not endpoint:
        return unavailable()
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
                        return unavailable("response_size_limit")
        import json

        return json.loads(body)
    except (ValueError, httpx.HTTPError):
        return unavailable("collector_unavailable")
