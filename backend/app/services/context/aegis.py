"""Small per-report graph. No stored history or free-form page text in this contract."""

import json
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from ...contracts import StrictModel
from ...core.network import redact_url
from ..observations import destination_relationship, page_available

Scope = Literal[
    "input", "fixture", "isolated_collector", "client_reported", "policy", "url_cnn", "multimodal"
]
Quality = Literal["observed", "reported", "derived", "missing"]
Action = Literal[
    "view", "sign_in", "payment", "provide_otp", "personal_details", "submit_form", "download"
]


class Provenance(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]{1,64}$")
    observed_at: AwareDatetime
    source: Scope
    quality: Quality
    scope: Literal["origin", "passive_html", "top_frame", "assessment"]
    limitations: list[str]


class Node(Provenance):
    type: Literal[
        "origin",
        "form",
        "category",
        "destination",
        "action",
        "limitation",
        "identity",
        "evidence",
        "model",
    ]
    label: str = Field(max_length=512)

    @model_validator(mode="after")
    def minimized(self):
        if self.type in {"origin", "destination"} and self.label != redact_url(self.label):
            raise ValueError("Origins only")
        return self


class Edge(StrictModel):
    source: str
    target: str
    label: Literal[
        "presents",
        "requests",
        "submits_toward",
        "relates_to",
        "limits",
        "supports",
        "conflicts",
        "redirects_to",
    ]
    provenance: Provenance


class Graph(StrictModel):
    version: Literal["interaction-1"] = "interaction-1"
    nodes: list[Node] = Field(max_length=200)
    edges: list[Edge] = Field(max_length=300)

    @model_validator(mode="after")
    def consistent(self):
        ids = {n.id for n in self.nodes}
        if len(ids) != len(self.nodes) or len({e.provenance.id for e in self.edges}) != len(
            self.edges
        ):
            raise ValueError("Duplicate identifier")
        for e in self.edges:
            if e.source not in ids or e.target not in ids or e.source == e.target:
                raise ValueError("Invalid relationship")
        return self

    def canonical(self):
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


class Assessment(StrictModel):
    action: Action
    destination: str | None
    sensitivity: Literal["ordinary", "personal", "sensitive", "software"]
    relationship: str
    outcome: Literal["insufficient", "review", "strong_warning", "no_specific_concern"]
    coverage: Literal["partial", "limited", "observed"]
    severity: Literal["unknown", "caution", "high"]
    intervention_eligible: bool
    refs: list[str] = Field(min_length=1)
    explanation: str
    guidance: str


class Result(StrictModel):
    policy_version: Literal["action-1"] = "action-1"
    graph: Graph
    assessments: list[Assessment]

    @model_validator(mode="after")
    def supported(self):
        ids = {n.id for n in self.graph.nodes}
        for item in self.assessments:
            if not set(item.refs) <= ids:
                raise ValueError("Missing assessment evidence")
        return self


def decisions(graph, coverage, live):
    nodes = {n.id: n for n in graph.nodes}
    links = {n.id: [] for n in graph.nodes}
    for edge in graph.edges:
        links[edge.source].append(nodes[edge.target])
    origin = nodes.get("page", nodes["origin"]).label
    view_refs = ["origin"] + [n.id for n in links["origin"] if n.type in {"limitation", "evidence"}]
    reasons = [n for n in links["origin"] if n.type == "evidence"]
    incomplete = coverage < 1 or any(n.type == "limitation" for n in links["origin"])
    yield Assessment(
        action="view",
        destination=nodes["origin"].label,
        sensitivity="ordinary",
        relationship="requested_origin",
        outcome="review" if reasons else "insufficient" if incomplete else "no_specific_concern",
        coverage="partial" if incomplete else "observed",
        severity="caution" if reasons else "unknown",
        intervention_eligible=False,
        refs=view_refs,
        explanation="Check the spelling and connection before relying on this address."
        if reasons
        else "The address alone cannot identify the operator.",
        guidance="Verify the address independently before sharing private details.",
    )
    for node in graph.nodes:
        if node.type == "action" and node.label == "download":
            yield Assessment(
                action="download",
                destination=None,
                sensitivity="software",
                relationship="unknown",
                outcome="review",
                coverage="limited",
                severity="caution",
                intervention_eligible=live,
                refs=[node.id],
                explanation="This type of file can run software. We have not inspected its contents.",
                guidance="Cancel if you did not expect this file.",
            )
        if node.type != "form":
            continue
        related = links[node.id]
        dest = next((n.label for n in related if n.type == "destination"), None)
        relation = destination_relationship(origin, dest) if dest else "unknown"
        fields = {n.label for n in related if n.type == "category"}
        mismatch = any(n.type == "identity" for n in related)
        actions = []
        if "password" in fields:
            actions.append("sign_in")
        if fields & {"banking", "card"}:
            actions.append("payment")
        if "otp" in fields:
            actions.append("provide_otp")
        if fields & {"address", "email", "phone"}:
            actions.append("personal_details")
        if live:
            actions = ["submit_form"]
        for action in actions:
            sensitive = action != "personal_details" and bool(
                fields & {"password", "card", "otp", "banking"}
            )
            warning = sensitive and bool(
                (dest and dest.startswith("http:")) or (mismatch and "password" in fields)
            )
            review = bool(
                warning or relation == "unrelated" or (sensitive and origin.startswith("http:"))
            )
            if warning:
                why = (
                    "The form sends sensitive information over an unencrypted connection."
                    if dest and dest.startswith("http:")
                    else "The sign-in branding does not match the service domains we could check."
                )
            elif not dest:
                why = "We could not determine where this form sends information."
            elif relation == "unrelated":
                why = "The form points to another website. It could be a hosted service, but we could not confirm its role."
            elif origin.startswith("http:"):
                why = "The page requesting your information was loaded without encryption."
            elif relation.startswith("known_"):
                why = "The destination matches a listed provider. Its connection to this website remains unverified."
            else:
                why = "This form points to the same site. We could not verify who operates it."
            yield Assessment(
                action=action,
                destination=dest,
                sensitivity="sensitive" if sensitive else "personal",
                relationship=relation,
                outcome="strong_warning" if warning else "review" if review else "insufficient",
                coverage="partial" if dest else "limited",
                severity="high" if warning else "caution" if review else "unknown",
                intervention_eligible=live and (sensitive or review),
                refs=["page" if "page" in nodes else "origin", node.id] + [n.id for n in related],
                explanation=why,
                guidance="Open the organization’s website independently and check the recipient before continuing.",
            )


def evaluate(
    url,
    page,
    identity,
    download,
    evidence,
    stamp,
    coverage,
    live=False,
    *,
    research_cnn=False,
    model_gap=False,
):
    nodes = []
    edges = []
    source = page.get("source", "policy")
    if source not in ("fixture", "isolated_collector", "client_reported"):
        source = "policy"

    def provenance(key, src, quality=None):
        return Provenance(
            id=key,
            source=src,
            observed_at=stamp,
            quality=quality
            or {"policy": "derived", "client_reported": "reported"}.get(src, "observed"),
            scope={
                "input": "origin",
                "policy": "assessment",
                "url_cnn": "origin",
                "multimodal": "assessment",
                "client_reported": "top_frame",
            }.get(src, "passive_html"),
            limitations=[
                {
                    "input": "Origin only",
                    "url_cnn": "Hostname only. No verification of page or owner.",
                    "multimodal": "Statistical estimate from observed features.",
                    "policy": "Derived from this assessment",
                    "client_reported": "Unverified browser report",
                    "fixture": "Synthetic demonstration",
                    "isolated_collector": "Passive HTML only",
                }[src]
            ],
        )

    def add(key, kind, label, src=source, parent=None, relation="presents", quality=None):
        nodes.append(Node(**provenance(key, src, quality).model_dump(), type=kind, label=label))
        if parent:
            edges.append(
                Edge(
                    source=parent,
                    target=key,
                    label=relation,
                    provenance=provenance(f"edge-{len(edges)}", src, quality),
                )
            )

    add("origin", "origin", url, "input")
    parent = "origin"
    if page.get("final_url") and page["final_url"] != url:
        add("page", "origin", page["final_url"], source, parent, "redirects_to")
        parent = "page"
    if not page_available(page) or page.get("binding_limited"):
        add(
            "limited",
            "limitation",
            "Page or form observations incomplete",
            "policy",
            "origin",
            "limits",
            "missing",
        )
    for e in sorted(evidence, key=lambda x: x["id"]):
        if e["category"] in {"URL", "DOMAIN"}:
            add(e["id"], "evidence", e["title"], "policy", "origin", "relates_to")
        elif e["category"] == "MODEL":
            add(e["id"], "evidence", e["title"], e["source"], "origin", "relates_to", "derived")
    if model_gap:
        add(
            "model-gap",
            "limitation",
            "Configured model unavailable",
            "policy",
            "origin",
            "limits",
            "missing",
        )
    if research_cnn:
        add(
            "cnn-research",
            "model",
            "Research inference excluded from decisions",
            "url_cnn",
            "origin",
            "relates_to",
            "derived",
        )
    for i, form in enumerate(page.get("form_bindings", [])[:12]):
        key = f"form-{i}"
        add(key, "form", "Form " + str(i + 1), source, parent)
        for field in sorted(set(form["fields"])):
            add(key + "-" + field, "category", field, source, key, "requests")
        if form.get("destination"):
            add(
                key + "-dest",
                "destination",
                redact_url(form["destination"]),
                source,
                key,
                "submits_toward",
            )
        else:
            add(
                key + "-missing",
                "limitation",
                "Recipient unavailable",
                "policy",
                key,
                "limits",
                "missing",
            )
        if (
            identity.get("is_impersonation_suspected")
            and "password" in form["fields"]
            and len(page["form_bindings"]) == 1
        ):
            add(
                key + "-identity",
                "identity",
                identity["claimed_service"],
                "policy",
                key,
                "conflicts",
            )
    if page.get("source") == "client_reported" and not page.get("form_bindings"):
        add(
            "aggregate",
            "limitation",
            "Browser observations have no per-form bindings",
            "policy",
            "origin",
            "limits",
            "missing",
        )
    if download.get("is_executable_or_script"):
        add("file", "action", "download", source, parent)
    graph = Graph(nodes=nodes, edges=edges)
    return Result(graph=graph, assessments=list(decisions(graph, coverage, live))).model_dump(
        mode="json"
    )


def interaction(url, action, details, stamp):
    page = {"source": "client_reported", "availability": "partial"}
    if action != "download_attempt":
        fields = details.get("field_categories", [])
        page["form_bindings"] = [{"destination": details.get("form_action_url"), "fields": fields}]
    return evaluate(
        url,
        page,
        {},
        {"is_executable_or_script": action == "download_attempt" and details.get("is_executable")},
        [],
        stamp,
        0.25,
        action in ("form_submit", "download_attempt"),
    )


def sensitivity(graph: Graph, coverage: float):
    """Offline only. Withhold relationship groups, retaining the original observations."""
    baseline = [x.outcome for x in decisions(graph, coverage, False)]
    changes = []
    for label in ("conflicts", "submits_toward"):
        subset = Graph(nodes=graph.nodes, edges=[e for e in graph.edges if e.label != label])
        changed = [x.outcome for x in decisions(subset, coverage, False)]
        if baseline != changed:
            changes.append(
                {
                    "hypothetical": True,
                    "group": label,
                    "observed_policy": baseline,
                    "withheld_policy": changed,
                }
            )
    return changes
