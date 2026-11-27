from __future__ import annotations

from ...application.agents.search_orchestrator import (
    TaskOutcome,
    filter_payload,
    insight_payload,
)
from ...application.errors import NotFoundError
from ...container import Container
from ...domain.repositories.ec_company_repository import EcCompanyFilter
from ..schemas.ec_companies import (
    AppliedFilter,
    ChatConversationDetailOut,
    ChatConversationsResult,
    ChatConversationSummaryOut,
    ChatInsight,
    ChatMessageOut,
    ChatRequest,
    ChatResponse,
    ChatTaskResult,
    EcCompaniesResult,
    EcCompanyOut,
    SalesIntelOut,
)


class EcCompaniesController:
    """Read-only search over the SuperCías open-data catalogue. The catalogue
    is shared reference data (Ecuador's whole registry), so it is NOT
    workspace-scoped — every authenticated user queries the same rows."""

    def __init__(self, container: Container) -> None:
        self._c = container

    def list(self, flt: EcCompanyFilter) -> EcCompaniesResult:
        repo = self._c.ec_companies_repo
        return EcCompaniesResult(
            items=[EcCompanyOut.from_entity(c) for c in repo.list(flt)],
            total=repo.count(flt),
        )

    def get(self, ruc: str) -> EcCompanyOut:
        company = self._c.ec_companies_repo.get_by_ruc(ruc)
        if company is None:
            raise NotFoundError(f"Compañía con RUC {ruc} no encontrada")
        return EcCompanyOut.from_entity(company)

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
        )
        search = out.search
        primary = search.primary
        return ChatResponse(
            answer=search.answer,
            intent=search.intent,
            mode=search.mode,
            suggestions=search.suggestions,
            applied_filter=AppliedFilter(**filter_payload(primary.filter)),
            results=[EcCompanyOut.from_entity(c) for c in primary.results],
            total=primary.total,
            conversation_id=out.conversation.id,
            title=out.conversation.title,
            seq=out.assistant_message.seq,
            tasks=[self._task_out(o) for o in search.tasks],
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
    def _task_out(outcome: TaskOutcome) -> ChatTaskResult:
        insight = insight_payload(outcome.insight)
        return ChatTaskResult(
            label=outcome.label,
            lookup=outcome.lookup,
            error=outcome.error,
            applied_filter=AppliedFilter(**filter_payload(outcome.filter)),
            total=outcome.total,
            results=[EcCompanyOut.from_entity(c) for c in outcome.results],
            insight=ChatInsight(**insight) if insight is not None else None,
            kind=outcome.kind,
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
