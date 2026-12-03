from __future__ import annotations

from ...application.agents.search_orchestrator import (
    TaskOutcome,
    filter_payload,
    insight_payload,
)
from ...application.discovery.scoring import RowScore
from ...application.errors import NotFoundError
from ...container import Container
from ...domain.clock import utcnow
from ...domain.entities.ec_company import EcCompany
from ...domain.repositories.ec_company_repository import EcCompanyFilter
from ...domain.services.company_facts import facts_from_company
from ...domain.services.product_scoring import score_company
from ..schemas.ec_companies import (
    AppliedFilter,
    ChatConversationDetailOut,
    ChatConversationsResult,
    ChatConversationSummaryOut,
    ChatInsight,
    ChatMessageOut,
    ChatRequest,
    ChatResponse,
    ChatState,
    ChatTaskResult,
    ExternalCompanyOut,
    EcCompaniesResult,
    EcCompanyOut,
    ProductOut,
    ProductScoreBrief,
    ProductScoreOut,
    ProductsResult,
    SalesIntelOut,
    UseCaseOut,
)

PE_COVERAGE_NOTE = "Aún no hay catálogo de empresas de Perú cargado."


def _with_scores(out: EcCompanyOut, rs) -> EcCompanyOut:
    if rs.best:
        out.best_product = ProductScoreBrief(**rs.best)
    if rs.active:
        out.product_score = ProductScoreBrief(**rs.active)
    return out


class EcCompaniesController:
    """Read-only search over the SuperCías open-data catalogue. The catalogue
    is shared reference data (Ecuador's whole registry), so it is NOT
    workspace-scoped — every authenticated user queries the same rows."""

    def __init__(self, container: Container) -> None:
        self._c = container

    def product_keys(self) -> set[str]:
        return set(self._c.product_catalog.get().products)

    def products(self) -> ProductsResult:
        cat = self._c.product_catalog.get()
        return ProductsResult(
            version=cat.version,
            products=[
                ProductOut(
                    key=p.key, name=p.name, description=p.description,
                    use_cases=[
                        UseCaseOut(key=u.key, name=u.name, description=u.description)
                        for u in p.use_cases
                    ],
                    departments=list(p.departments), titles=list(p.titles),
                )
                for p in cat.products.values()
            ],
        )

    def list(self, flt: EcCompanyFilter) -> EcCompaniesResult:
        repo = self._c.ec_companies_repo
        # A búsqueda by name/RUC (q) still finds a client; browsing filters
        # for prospects never lists them.
        if not flt.q:
            flt = self._c.client_exclusion().apply(flt)
        companies = repo.list(flt)
        items = self.rows(companies, flt.product_key)
        note = None
        if "PE" in {c.upper() for c in flt.countries} and repo.count(
            EcCompanyFilter(countries=("PE",), limit=1)
        ) == 0:
            note = PE_COVERAGE_NOTE
        return EcCompaniesResult(
            items=items,
            total=repo.count(flt),
            offset=flt.offset,
            limit=flt.limit,
            coverage_note=note,
        )

    def get(self, ruc: str, country: str = "EC") -> EcCompanyOut:
        company = self._c.ec_companies_repo.get_by_ruc(ruc, country=country)
        if company is None:
            raise NotFoundError(f"Compañía con RUC {ruc} no encontrada")
        out = EcCompanyOut.from_entity(company)
        scores = self._live_scores(company)
        out.opportunities = [ProductScoreOut.from_score(sc) for sc in scores]
        if scores:
            out.best_product = out.opportunities[0].brief()
        return out

    # -- puntuación -------------------------------------------------------
    def _live_scores(self, c: EcCompany):
        cat = self._c.product_catalog.get()
        return score_company(facts_from_company(c), cat, reference_year=utcnow().year)

    def rows(self, companies: list[EcCompany], active: str | None) -> list[EcCompanyOut]:
        scorer = self._c.company_scorer
        return [
            _with_scores(EcCompanyOut.from_entity(c), rs)
            for c, rs in zip(companies, scorer.rows(companies, active))
        ]

    def stats(self) -> dict:
        return self._c.ec_companies_repo.stats()


class EcChatController:
    """Conversational search (orchestrator–worker) over the same catalogue.

    The catalogue is shared, but each conversation THREAD belongs to the
    caller's workspace — hence the separate controller carrying identity."""

    def __init__(self, container: Container, workspace_id: str, user_id: str) -> None:
        self._c = container
        self._workspace_id = workspace_id
        self._user_id = user_id

    def chat(self, body: ChatRequest) -> ChatResponse:
        out = self._c.conversational_search_uc.execute(
            workspace_id=self._workspace_id,
            message=body.message,
            conversation_id=body.conversation_id,
            user_id=self._user_id,
            context=body.context.model_dump() if body.context is not None else None,
            patch=body.patch.model_dump(exclude_none=True) if body.patch is not None else None,
            limit=body.limit,
        )
        search = out.search
        primary = search.primary
        tasks = [self._task_out(o) for o in search.tasks]
        return ChatResponse(
            answer=search.answer,
            intent=search.intent,
            mode=search.mode,
            suggestions=search.suggestions,
            applied_filter=AppliedFilter(**filter_payload(primary.filter, primary.coverage)),
            results=tasks[0].results if tasks else [],
            total=primary.total,
            conversation_id=out.conversation.id,
            title=out.conversation.title,
            seq=out.assistant_message.seq,
            tasks=tasks,
            state=(
                ChatState(**search.state.to_contract()) if search.state is not None else None
            ),
            intent_type=search.intent_type,
            notes=list(search.notes),
        )

    def conversations(self) -> ChatConversationsResult:
        rows = self._c.conversational_search_uc.list_conversations(self._workspace_id)
        return ChatConversationsResult(
            items=[
                ChatConversationSummaryOut(
                    id=r.id,
                    title=r.title,
                    message_count=r.message_count,
                    created_at=r.created_at,
                    updated_at=r.updated_at,
                )
                for r in rows
            ]
        )

    def conversation(self, conversation_id: str) -> ChatConversationDetailOut:
        conv = self._c.conversational_search_uc.get_conversation(
            self._workspace_id, conversation_id
        )
        return ChatConversationDetailOut(
            id=conv.id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=[
                ChatMessageOut(
                    seq=m.seq,
                    role=m.role,
                    content=m.content,
                    created_at=m.created_at,
                    payload=m.payload,
                )
                for m in conv.messages
            ],
        )

    @staticmethod
    def _rows(outcome: TaskOutcome) -> list[EcCompanyOut]:
        rows = []
        for i, c in enumerate(outcome.results):
            rs: RowScore | None = outcome.row_scores[i] if i < len(outcome.row_scores) else None
            out = EcCompanyOut.from_entity(c)
            rows.append(_with_scores(out, rs) if rs is not None else out)
        return rows

    @classmethod
    def _task_out(cls, outcome: TaskOutcome) -> ChatTaskResult:
        insight = insight_payload(outcome.insight)
        return ChatTaskResult(
            label=outcome.label,
            lookup=outcome.lookup,
            error=outcome.error,
            applied_filter=AppliedFilter(**filter_payload(outcome.filter, outcome.coverage)),
            total=outcome.total,
            results=cls._rows(outcome),
            insight=ChatInsight(**insight) if insight is not None else None,
            kind=outcome.kind,
            offset=outcome.offset,
            limit=outcome.limit,
            has_more=outcome.has_more,
            notes=list(outcome.notes),
            external_results=[ExternalCompanyOut(**c.as_dict()) for c in outcome.external],
            external_note=outcome.external_note,
            score_explanation=(
                ProductScoreOut(**outcome.explanation) if outcome.explanation else None
            ),
            sales_intel=(
                SalesIntelOut(**outcome.sales_intel.as_dict())
                if outcome.sales_intel is not None
                else None
            ),
        )


class EcSalesIntelController:
    """Ficha de venta by RUC. Workspace-scoped: it creates/reads the account
    (TargetCompany) the registry company is promoted into."""

    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._workspace_id = workspace_id

    def sales_intel(
        self, ruc: str, *, domain: str | None = None, refresh: bool = False
    ) -> SalesIntelOut:
        intel = self._c.ec_sales_intel_uc.execute(
            self._workspace_id, ruc, domain=domain, refresh=refresh
        )
        return SalesIntelOut(**intel.as_dict())
