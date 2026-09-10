from __future__ import annotations

from ...domain.entities.sales_profile import SalesProfile
from ...domain.repositories.sales_profile_repository import SalesProfileRepository
from ...domain.value_objects.linkedin_url import LinkedInUrl
from ..dto.commands import (
    CreateSalesProfileCommand,
    ImportProfilesCommand,
)
from ..errors import ConflictError, ValidationError


class CreateSalesProfile:
    def __init__(self, profiles: SalesProfileRepository) -> None:
        self._profiles = profiles

    def execute(self, cmd: CreateSalesProfileCommand) -> SalesProfile:
        try:
            normalized = LinkedInUrl(cmd.profile_url).normalized
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        if self._profiles.get_by_url(cmd.workspace_id, normalized):
            raise ConflictError(f"Profile already monitored: {normalized}")

        profile = SalesProfile(
            workspace_id=cmd.workspace_id,
            profile_url=cmd.profile_url,
            name=cmd.name.strip(),
            topic=cmd.topic.strip(),
            notes=cmd.notes,
        )
        return self._profiles.add(profile)


class ImportSalesProfiles:
    """Bulk import; skips duplicates and reports per-row outcome."""

    def __init__(self, profiles: SalesProfileRepository) -> None:
        self._profiles = profiles

    def execute(self, cmd: ImportProfilesCommand) -> dict:
        created: list[SalesProfile] = []
        skipped: list[str] = []
        errors: list[dict] = []
        seen: set[str] = set()

        for row in cmd.profiles:
            try:
                normalized = LinkedInUrl(row.profile_url).normalized
            except ValueError as exc:
                errors.append({"profile_url": row.profile_url, "error": str(exc)})
                continue
            if normalized in seen or self._profiles.get_by_url(cmd.workspace_id, normalized):
                skipped.append(normalized)
                continue
            seen.add(normalized)
            profile = SalesProfile(
                workspace_id=cmd.workspace_id,
                profile_url=row.profile_url,
                name=(row.name or normalized).strip(),
                topic=(row.topic or "").strip(),
                notes=row.notes,
            )
            created.append(self._profiles.add(profile))

        return {
            "created": created,
            "created_count": len(created),
            "skipped_count": len(skipped),
            "errors": errors,
        }


class ListSalesProfiles:
    def __init__(self, profiles: SalesProfileRepository) -> None:
        self._profiles = profiles

    def execute(self, workspace_id: str, active_only: bool = False) -> list[SalesProfile]:
        return self._profiles.list(workspace_id, active_only=active_only)
