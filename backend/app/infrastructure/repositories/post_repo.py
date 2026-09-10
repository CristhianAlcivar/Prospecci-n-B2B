from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.linkedin_post import LinkedInPost
from ...domain.repositories.post_repository import PostRepository
from ..database.models import LinkedInPostModel
from .mappers import post_to_entity, post_to_model


class SqlPostRepository(PostRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add_many(self, posts: list[LinkedInPost]) -> list[LinkedInPost]:
        if not posts:
            return posts
        with self._sf() as s:
            s.add_all([post_to_model(p) for p in posts])
            s.commit()
        return posts

    def get(self, post_id: str) -> LinkedInPost | None:
        with self._sf() as s:
            row = s.get(LinkedInPostModel, post_id)
            return post_to_entity(row) if row else None

    def list_by_profile(self, sales_profile_id: str) -> list[LinkedInPost]:
        with self._sf() as s:
            stmt = (
                select(LinkedInPostModel)
                .where(LinkedInPostModel.sales_profile_id == sales_profile_id)
                .order_by(LinkedInPostModel.discovered_at.desc())
            )
            return [post_to_entity(r) for r in s.scalars(stmt).all()]
