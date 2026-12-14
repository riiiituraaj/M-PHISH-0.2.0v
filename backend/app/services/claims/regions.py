"""Neutral vocabulary for the existing public page title. No authority or risk claims."""

import re

# Curated English vocabulary, not official references. Keep new locales opt-in
# until the language and accompanying safety copy have been reviewed together.
CATALOGS = {
    "en-IN": {
        "Banking": r"\b(?:net ?banking|bank(?:ing)?|ifsc)\b",
        "UPI payment": r"\b(?:upi|unified payments interface)\b",
        "Identity verification": r"\b(?:e-?kyc|kyc|know your customer)\b",
        "Public services": r"\b(?:government services?|citizen portal)\b",
        "Recruitment": r"\b(?:jobs?|recruitment|internships?)\b",
        "Education": r"\b(?:scholarships?|examinations?|exam results?|admit card)\b",
        "Delivery": r"\b(?:courier|delivery|parcel tracking)\b",
        "Investments": r"\b(?:investments?|mutual funds?)\b",
        "QR code": r"\bqr(?: code)?\b",
    }
}
PENDING_REVIEW = frozenset({"hi-IN", "as-IN"})


def topics(page: dict, locale: str = "en-IN") -> list[str]:
    if page.get("source") not in {"isolated_collector", "fixture"}:
        return []
    title = str(page.get("title") or "")[:200].casefold()
    return [label for label, term in CATALOGS.get(locale, {}).items() if re.search(term, title)]
