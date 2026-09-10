"""Unit tests for the homepage scrapers + expanded tech catalog."""
from __future__ import annotations

from app.infrastructure.tech_detection.signatures import (
    category_of,
    detect_in_html,
    detect_stack,
    extract_description,
    extract_emails,
    extract_linkedin,
    extract_title,
)

_HTML = """
<html><head>
<title>  Acme   Contact Center  </title>
<meta name="description" content="Soluciones de experiencia de cliente para banca.">
<script src="https://app.five9.com/x.js"></script>
<script src="https://www.google-analytics.com/ga.js"></script>
<link href="/wp-content/themes/x.css">
</head><body>
Contáctanos: ventas@acme.com o soporte@acme.com
<img src="logo@2x.png">
<a href="https://www.linkedin.com/company/acme-cx">LinkedIn</a>
</body></html>
"""


def test_detects_competitor_ccaas():
    found = detect_in_html(_HTML)
    assert "Five9" in found
    assert category_of(found) == "competitor"


def test_detects_cisco_and_amazon_connect():
    cisco = detect_in_html('<script src="/desktop/finesse/x.js"></script>')
    assert "Cisco" in cisco
    aws = detect_in_html('<script src="https://x/connect-streams-min.js"></script>')
    assert "Amazon Connect" in aws
    assert category_of(aws) == "competitor"


def test_detects_general_stack():
    stack = detect_stack(_HTML)
    assert "Google Analytics" in stack
    assert "WordPress" in stack
    assert "Five9" not in stack  # CCaaS lives in the main catalog, not the stack


def test_extracts_title_collapsing_whitespace():
    assert extract_title(_HTML) == "Acme Contact Center"


def test_extracts_description():
    assert extract_description(_HTML) == "Soluciones de experiencia de cliente para banca."


def test_extracts_linkedin_company_url():
    assert extract_linkedin(_HTML) == "https://www.linkedin.com/company/acme-cx"


def test_extracts_emails_and_skips_image_noise():
    emails = extract_emails(_HTML)
    assert "ventas@acme.com" in emails
    assert "soporte@acme.com" in emails
    assert all("@2x" not in e for e in emails)


def test_missing_fields_return_none():
    assert extract_title("<html></html>") is None
    assert extract_description("<html></html>") is None
    assert extract_linkedin("<html></html>") is None
    assert extract_emails("<html></html>") == []
