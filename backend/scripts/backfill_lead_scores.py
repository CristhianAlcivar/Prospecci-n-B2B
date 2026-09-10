# One-off backfill: score/classify leads created before import-time scoring
# existed. Joins each unscored lead to its TargetCompany via the domain tag
# and applies the same relevance/score rules the pipeline now uses at import.
#
# Run inside the backend container (uses its DATABASE_URL):
#   Get-Content backend\scripts\backfill_lead_scores.py -Raw |
#     docker exec -i prospeccin-b2b-backend-1 python -
# Or locally from backend/:  .venv\Scripts\python.exe scripts\backfill_lead_scores.py
from app.container import Container
from app.domain.repositories.lead_repository import LeadFilter
from app.domain.services.scoring_policy import ScoringSignals

c = Container()
ws = c.default_workspace_id
leads = c.leads_repo.list(LeadFilter(workspace_id=ws, limit=1000))
fixed = skipped = 0
for lead in leads:
    if lead.score is not None:
        skipped += 1
        continue
    company = None
    for tag in lead.tags:
        if "." in tag:  # domain-style tag set by the pipeline/discover flows
            company = c.target_companies_repo.find_by_domain(ws, tag)
            if company is not None:
                break
    relevant = None
    note = None
    topic = 0.0
    if company is not None:
        if company.researched_at is not None and company.fit_score is not None:
            relevant = company.fit_score >= 50
            note = company.fit_reason or company.research_summary[:300]
            topic = company.fit_score / 100
        elif company.tech_category == "competitor":
            relevant = True
            note = company.tech_verdict
            topic = 0.8
    if relevant is not None:
        lead.set_relevance(relevant, note)
    signals = ScoringSignals(
        relevant=lead.relevant,
        sentiment=lead.sentiment,
        seniority=lead.headline,
        enrichment_completeness=(lead.enrichment.completeness if lead.enrichment else 0.0),
        has_email=bool(lead.enrichment and lead.enrichment.email),
        topic_relevance=topic,
    )
    lead.attach_score(c.scoring_policy.compute(lead.id, signals))
    c.leads_repo.update(lead)
    fixed += 1
print(f"backfill: {fixed} leads puntuados, {skipped} ya tenian score")
