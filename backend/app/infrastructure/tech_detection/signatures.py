"""Technology signatures + pure detection helpers (no I/O).

Genesys is just the example "target" — edit SIGNATURES to detect ANY
technology or competitor. Shared by the HttpTechDetector adapter and the
standalone scripts/tech_detector.py CLI so both stay in sync.
"""
from __future__ import annotations

import re

# tech -> (category, [case-insensitive substrings to find in the page HTML]).
#   "target"     = the product you SELL (here: Genesys, the example)
#   "competitor" = a rival product (its users are prime switch leads)
SIGNATURES: dict[str, tuple[str, list[str]]] = {
    # ---- TARGET (example: you sell Genesys) ----
    "Genesys": ("target", [
        "apps.mypurecloud.", "api.mypurecloud.", "mypurecloud",
        "_genesys", "purecloud-v2-sockets", "genesys.com/widgets",
        "cxbus", "genesyscloud",
    ]),
    # ---- COMPETITORS (CCaaS / chat) ----
    "Five9": ("competitor", ["five9.com", "app.five9."]),
    "NICE CXone": ("competitor", ["niceincontact", "nice-incontact", "incontact.com", "cxone"]),
    "Talkdesk": ("competitor", ["talkdesk.com", "talkdeskapp", "talkdeskid"]),
    "Twilio Flex": ("competitor", ["flex.twilio.com", "taskrouter", "twilio.com/flex"]),
    "Zendesk": ("competitor", ["zendesk.com", "zdassets.com", "static.zdassets.com"]),
    "Intercom": ("competitor", ["widget.intercom.io", "intercomcdn.com", "intercom.io"]),
    "LivePerson": ("competitor", ["liveperson.net", "lpsnmedia", "lpcdn."]),
    "Freshworks": ("competitor", ["wchat.freshchat.com", "freshchat", "freshworks.com"]),
    "Avaya": ("competitor", ["avaya.com", "avayacloud"]),
    "Cisco": ("competitor", ["webexcc", "finesse", "uccx", "ciscoccx", "webex contact center"]),
    "Amazon Connect": ("competitor", [
        "amazon connect", "amazonconnect", "connect-streams", "connect.aws", "ccp-v2",
    ]),
}


def detect_in_html(html: str) -> list[str]:
    """Return the technologies whose signatures appear in the HTML."""
    hay = html.lower()
    return [
        tech
        for tech, (_cat, patterns) in SIGNATURES.items()
        if any(p.lower() in hay for p in patterns)
    ]


def category_of(found: list[str]) -> str:
    """Collapse detected techs into one bucket: target | competitor | none."""
    cats = {SIGNATURES[t][0] for t in found}
    if "target" in cats:
        return "target"
    if "competitor" in cats:
        return "competitor"
    return "none"


def verdict_of(found: list[str]) -> str:
    """Human, sales-oriented verdict (generic — names the actual techs)."""
    targets = [t for t in found if SIGNATURES[t][0] == "target"]
    rivals = [t for t in found if SIGNATURES[t][0] == "competitor"]
    if targets:
        return f"USA TU PRODUCTO ({', '.join(targets)}) — cliente / expansión"
    if rivals:
        return f"PROSPECTO CALIENTE — usa competidor: {', '.join(rivals)}"
    return "sin CCaaS detectado — prospecto frío / revisar"


# --- General tech stack (neutral, NOT part of the CCaaS verdict) --------
# High-hit-rate technologies so an analyzed site shows something useful even
# when no CCaaS is present. name -> [case-insensitive substrings].
STACK_SIGNATURES: dict[str, list[str]] = {
    "Salesforce": ["salesforce.com", "force.com", "lightning.force"],
    "HubSpot": ["hs-scripts.com", "hsforms", "hubspot.com", "js.hs-banner.com"],
    "Marketo": ["marketo.net", "mktoresp", "munchkin.js"],
    "Google Analytics": ["google-analytics.com", "googletagmanager.com", "gtag("],
    "Segment": ["cdn.segment.com", "analytics.min.js"],
    "Hotjar": ["hotjar.com", "static.hotjar"],
    "WordPress": ["wp-content", "wp-includes"],
    "Shopify": ["cdn.shopify.com", "myshopify.com"],
    "Wix": ["static.wixstatic.com", "wix.com"],
    "Webflow": ["assets.website-files.com", "webflow.com"],
    "Drupal": ["drupal-settings-json", "sites/default/files"],
    "Cloudflare": ["cdnjs.cloudflare.com", "cloudflareinsights", "__cf_bm"],
    "Drift": ["drift.com", "driftt.com"],
}


def detect_stack(html: str) -> list[str]:
    """Detect general (non-CCaaS) technologies for extra context."""
    hay = html.lower()
    return [name for name, pats in STACK_SIGNATURES.items() if any(p in hay for p in pats)]


# --- Lightweight homepage scrapers (best-effort, never raise) -----------
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_DESC_RE = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
    re.IGNORECASE | re.DOTALL,
)
_LINKEDIN_RE = re.compile(
    r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/company/[A-Za-z0-9_\-%.]+", re.IGNORECASE
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_EMAIL_NOISE = ("@2x", "@3x", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
                "example.", "sentry", "wixpress", "@media")


def extract_title(html: str) -> str | None:
    m = _TITLE_RE.search(html)
    if not m:
        return None
    return (re.sub(r"\s+", " ", m.group(1)).strip()[:200]) or None


def extract_description(html: str) -> str | None:
    m = _DESC_RE.search(html)
    if not m:
        return None
    return (re.sub(r"\s+", " ", m.group(1)).strip()[:300]) or None


def extract_linkedin(html: str) -> str | None:
    m = _LINKEDIN_RE.search(html)
    return m.group(0) if m else None


def extract_emails(html: str, limit: int = 5) -> list[str]:
    out: list[str] = []
    for raw in _EMAIL_RE.findall(html):
        e = raw.lower()
        if any(bad in e for bad in _EMAIL_NOISE):
            continue
        if e not in out:
            out.append(e)
        if len(out) >= limit:
            break
    return out


_DROP_BLOCKS_RE = re.compile(
    r"<(script|style|noscript|svg|head)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_TAG_RE = re.compile(r"<[^>]+>")


def extract_visible_text(html: str, limit: int = 2500) -> str:
    """Visible page text (tags stripped), capped — raw material for the
    LLM research agent so it can understand what the company does."""
    cleaned = _DROP_BLOCKS_RE.sub(" ", html)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = re.sub(r"&[a-z#0-9]+;", " ", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()[:limit]
