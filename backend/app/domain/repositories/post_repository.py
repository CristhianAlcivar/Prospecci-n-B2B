from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.linkedin_post import LinkedInPost


class PostRepository(ABC):
    @abstractmethod
    def add_many(self, posts: list[LinkedInPost]) -> list[LinkedInPost]: ...

    @abstractmethod
    def get(self, post_id: str) -> LinkedInPost | None: ...

    @abstractmethod
    def list_by_profile(self, sales_profile_id: str) -> list[LinkedInPost]: ...
