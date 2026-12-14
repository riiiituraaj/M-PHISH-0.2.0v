"""Bounded passive page measurements shared with the offline dual-head CNN."""

import numpy as np

PAGE_FIELDS = (
    "LineOfCode",
    "LargestLineLength",
    "HasTitle",
    "HasFavicon",
    "HasDescription",
    "NoOfiFrame",
    "HasSubmitButton",
    "HasHiddenFields",
    "HasPasswordField",
    "NoOfImage",
    "NoOfCSS",
    "NoOfJS",
    "NoOfSelfRef",
    "NoOfEmptyRef",
    "NoOfExternalRef",
)


ACTIVE_FIELDS = PAGE_FIELDS[2:12]


def transform(x):
    # Ignore code length, line length and link counts which are especially
    # sensitive to formatting or collection differences in this snapshot.
    x = np.asarray(x, dtype=np.float64)
    if (
        x.ndim not in (1, 2)
        or x.shape[-1] != len(ACTIVE_FIELDS)
        or not np.isfinite(x).all()
        or (x < 0).any()
    ):
        raise ValueError("Invalid page measurement")
    return np.log1p(np.minimum(x, 50))


class PageMeasurements:
    """Transient counts only. Never retain input attributes or field values."""

    def __init__(self):
        self.counts = dict.fromkeys(ACTIVE_FIELDS, 0)

    def observe(self, tag, attrs):
        def words(key):
            return str(attrs.get(key) or "").casefold().split()

        c = self.counts
        if tag == "title":
            c["HasTitle"] = 1
        elif tag == "link":
            relations = words("rel")
            if "icon" in relations:
                c["HasFavicon"] = 1
            if "stylesheet" in relations:
                c["NoOfCSS"] += 1
        elif tag == "style":
            c["NoOfCSS"] += 1
        elif tag == "meta" and "description" in words("name"):
            c["HasDescription"] = 1
        elif tag == "img":
            c["NoOfImage"] += 1
        elif tag == "script":
            c["NoOfJS"] += 1
        elif tag == "iframe":
            c["NoOfiFrame"] += 1
        elif tag in {"input", "button"}:
            kind = str(attrs.get("type") or ("submit" if tag == "button" else "")).casefold()
            key = {
                "submit": "HasSubmitButton",
                "hidden": "HasHiddenFields",
                "password": "HasPasswordField",
            }.get(kind)
            if key:
                c[key] = 1


def trusted_counts(page, host):
    """A client aggregate or a redirected page cannot stand in for this host's HTML."""
    from urllib.parse import urlsplit

    if (
        page.get("source") not in ("fixture", "isolated_collector")
        or page.get("availability") != "available"
        or page.get("html_available") is not True
    ):
        return None
    final = page.get("final_url")
    if page["source"] == "isolated_collector" and not final:
        return None
    try:
        if final and (not isinstance(final, str) or urlsplit(final).hostname != host):
            return None
    except ValueError:
        return None
    values = page.get("_cnn_counts")
    if not isinstance(values, dict) or set(values) != set(ACTIVE_FIELDS):
        return None
    counts = tuple(values[key] for key in ACTIVE_FIELDS)
    if any(
        type(v) is not int or not 0 <= v <= (1 if k.startswith("Has") else 1_000_000)
        for k, v in zip(ACTIVE_FIELDS, counts, strict=True)
    ):
        return None
    return counts
