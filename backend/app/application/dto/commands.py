"""Command / result DTOs for use cases (the application's public API)."""
from __future__ import annotations

from dataclasses import dataclass, field

from ...domain.value_objects.enums import DraftChannel
from .external import ProspectFilters


@dataclass
class CreateSalesProfileCommand:
    workspace_id: str
    profile_url: str
    name: str
    topic: str
    notes: str | None = None


@dataclass
class ImportProfilesCommand:
    workspace_id: str
    profiles: list[CreateSalesProfileCommand] = field(default_factory=list)


@dataclass
class RunProspectingCommand:
    workspace_id: str
    sales_profile_ids: list[str] | None = None  # None -> all active profiles
    posts_per_profile: int = 5
    engagers_per_post: int = 20
    trigger: str = "manual"


@dataclass
class RunCompanyPipelineCommand:
    """Drives the weekly 'descubrir → enriquecer → calificar' company flow."""

    workspace_id: str
    filters: ProspectFilters
    trigger: str = "manual"  # manual | scheduled
    max_companies: int = 50
    source_filter_name: str | None = None


@dataclass
class GenerateDraftCommand:
    lead_id: str
    workspace_id: str
    channel: DraftChannel = DraftChannel.LINKEDIN
    instructions: str | None = None


@dataclass
class KnowledgeSearchQuery:
    workspace_id: str
    query: str
    top_k: int = 5


@dataclass
class KnowledgeSearchHit:
    content: str
    score: float
    document_id: str | None = None
    title: str | None = None
    doc_type: str | None = None


@dataclass
class KnowledgeSearchResult:
    query: str
    hits: list[KnowledgeSearchHit] = field(default_factory=list)
    used_static_context: bool = False
