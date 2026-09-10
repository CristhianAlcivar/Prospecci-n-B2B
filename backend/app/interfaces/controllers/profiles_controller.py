from __future__ import annotations

from ...application.dto.commands import CreateSalesProfileCommand, ImportProfilesCommand
from ...container import Container
from ..schemas.profiles import (
    ProfileImportRequest,
    ProfileImportResult,
    SalesProfileCreate,
    SalesProfileOut,
)


class ProfilesController:
    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._ws = workspace_id

    def list(self) -> list[SalesProfileOut]:
        profiles = self._c.list_profiles_uc.execute(self._ws)
        return [SalesProfileOut.from_entity(p) for p in profiles]

    def create(self, body: SalesProfileCreate) -> SalesProfileOut:
        cmd = CreateSalesProfileCommand(
            workspace_id=self._ws,
            profile_url=body.profile_url,
            name=body.name,
            topic=body.topic,
            notes=body.notes,
        )
        return SalesProfileOut.from_entity(self._c.create_profile_uc.execute(cmd))

    def import_profiles(self, body: ProfileImportRequest) -> ProfileImportResult:
        cmd = ImportProfilesCommand(
            workspace_id=self._ws,
            profiles=[
                CreateSalesProfileCommand(
                    workspace_id=self._ws,
                    profile_url=row.profile_url,
                    name=row.name or "",
                    topic=row.topic or "",
                    notes=row.notes,
                )
                for row in body.profiles
            ],
        )
        result = self._c.import_profiles_uc.execute(cmd)
        return ProfileImportResult(
            created_count=result["created_count"],
            skipped_count=result["skipped_count"],
            errors=result["errors"],
            created=[SalesProfileOut.from_entity(p) for p in result["created"]],
        )
