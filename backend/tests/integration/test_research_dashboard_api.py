"""Integration tests for the research dashboard (panel de investigación)."""
from __future__ import annotations

from datetime import timedelta

from app.domain.clock import utcnow
from app.domain.entities.target_company import TargetCompany


def test_research_dashboard_aggregates_and_lists_recent(_live_app, client):
    app, _c = _live_app
    repo = app.state.container.target_companies_repo
    ws = app.state.container.default_workspace_id

    # Investigated company with evidence + signals (the interesting one).
    repo.add(
        TargetCompany(
            workspace_id=ws,
            domain="res-hot.com",
            name="Res Hot",
            industry="Banca",
            status="qualified",
            fit_score=85,
            research_summary="Banco grande con CX omnicanal.",
            fit_reason="Encaja por industria y tamaño.",
            suggested_approach="Contactar al director de CX.",
            researched_at=utcnow(),
            research_evidence=[
                {"url": "https://res-hot.com/", "title": "Home", "source": "site", "snippet": "..."},
                {"url": "https://res-hot.com/nosotros", "title": "Nosotros", "source": "site", "snippet": "..."},
                {"url": "https://prensa.ec/res-hot", "title": "Noticia", "source": "web", "snippet": "..."},
            ],
            evidence_collected_at=utcnow(),
            buy_signals=[{"category": "expansion", "description": "abre sucursal", "strength": "alta", "source": None}],
            signal_score=20,
            signals_checked_at=utcnow(),
        )
    )
    # Investigated earlier, low fit, no evidence.
    repo.add(
        TargetCompany(
            workspace_id=ws,
            domain="res-cold.com",
            name="Res Cold",
            status="review",
            fit_score=20,
            research_summary="Poco encaje.",
            researched_at=utcnow() - timedelta(days=3),
        )
    )
    # Never investigated -> counts as pending only.
    repo.add(
        TargetCompany(workspace_id=ws, domain="res-pending.com", name="Res Pending")
    )

    r = client.get("/api/companies/research-dashboard")
    assert r.status_code == 200, r.text
    body = r.json()

    t = body["totals"]
    assert t["companies"] >= 3
    assert t["researched"] >= 2
    assert t["pending"] >= 1
    assert t["with_evidence"] >= 1
    assert t["evidence_site"] >= 2 and t["evidence_web"] >= 1
    assert t["evidence_pages"] == t["evidence_site"] + t["evidence_web"]
    assert t["fit_high"] >= 1 and t["fit_low"] >= 1
    assert t["with_signals"] >= 1 and t["signals_total"] >= 1
    assert t["by_status"].get("qualified", 0) >= 1

    # Most recently investigated first, with its evidence and per-source counts.
    recent = body["recent"]
    assert recent, "expected recent investigations"
    names = [c["name"] for c in recent]
    assert names.index("Res Hot") < names.index("Res Cold")
    hot = next(c for c in recent if c["name"] == "Res Hot")
    assert hot["evidence_site"] == 2 and hot["evidence_web"] == 1
    assert len(hot["evidence"]) == 3
    assert hot["buy_signals_count"] == 1
    assert hot["account_band"] is not None
    # Pending company never shows among recent investigations.
    assert "Res Pending" not in names


def test_research_dashboard_requires_auth(_live_app, anon_client):
    assert anon_client.get("/api/companies/research-dashboard").status_code == 401
