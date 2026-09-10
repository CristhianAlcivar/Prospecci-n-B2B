"""Deterministic mock crawler. Produces realistic, reproducible sample
data so the prospecting pipeline runs end-to-end with no real scraping
(LinkedIn scraping is ToS-restricted and out of scope for the MVP).

The same person can engage with several posts, exercising dedup."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from ...application.dto.external import RawEngager, RawPost
from ...application.ports.crawler import CrawlerPort
from ...domain.clock import utcnow

# A small reusable pool of engagers with varied seniority / sentiment.
_PEOPLE = [
    ("Lucía Fernández", "VP of Sales en NubeCRM", "lucia-fernandez", "comment",
     "Excelente reflexión, totalmente de acuerdo. Justo estamos con esto."),
    ("Carlos Méndez", "Director Comercial en LogiTech LATAM", "carlos-mendez", "comment",
     "Muy interesante, ¿tenéis datos del impacto en pipeline?"),
    ("Ana Torres", "Growth Manager en SaaSify", "ana-torres", "comment",
     "Gracias por compartir, me viene genial para el equipo."),
    ("Diego Ramírez", "Founder & CEO en LeadSpark", "diego-ramirez", "repost", None),
    ("María López", "Head of Marketing B2B en Conversia", "maria-lopez", "comment",
     "No estoy del todo de acuerdo, me parece caro para pymes."),
    ("Javier Ruiz", "SDR en OutboundLabs", "javier-ruiz", "like", None),
    ("Sofía Castro", "Revenue Operations Lead en Pipedata", "sofia-castro", "comment",
     "Brillante, justo el enfoque que buscábamos."),
    ("Pablo Gómez", "Account Executive en CloudDeals", "pablo-gomez", "reaction", None),
    ("Elena Navarro", "CMO en BrandUp", "elena-navarro", "comment",
     "Interesante aunque le falta aterrizar en números."),
    ("Tomás Herrera", "Business Development Manager en Scaleo", "tomas-herrera", "like", None),
    ("Valentina Cruz", "Sales Enablement en Northstar", "valentina-cruz", "comment",
     "Me encanta, lo comparto con ventas."),
    ("Andrés Pizarro", "Consultor independiente", "andres-pizarro", "reaction", None),
]


def _seed(value: str) -> int:
    return int(hashlib.md5(value.encode("utf-8")).hexdigest(), 16)


class MockCrawler(CrawlerPort):
    def discover_posts(self, profile_url: str, topic: str, limit: int = 10) -> list[RawPost]:
        author = self._author(profile_url)
        base = _seed(profile_url + topic)
        now = utcnow()
        posts: list[RawPost] = []
        n = max(1, min(limit, 8))
        for i in range(n):
            tag = topic.replace(" ", "")
            content = (
                f"Reflexiones sobre {topic}: cómo aplicamos {topic} para mejorar la "
                f"prospección y las ventas B2B este trimestre. Caso práctico #{i + 1}. "
                f"#{tag} #ventas #b2b"
            )
            posts.append(
                RawPost(
                    post_url=f"{profile_url}/recent-activity/post-{base % 100000}-{i}",
                    author_name=author,
                    content=content,
                    posted_at=now - timedelta(days=i * 2 + 1),
                    engagement_count=20 + (base >> (i + 1)) % 80,
                    raw={"mock": True, "topic": topic},
                )
            )
        return posts

    def extract_engagers(self, post_url: str, limit: int = 50) -> list[RawEngager]:
        seed = _seed(post_url)
        count = min(limit, 4 + seed % 5)  # 4..8 engagers per post
        engagers: list[RawEngager] = []
        for i in range(count):
            name, headline, slug, etype, comment = _PEOPLE[(seed + i * 7) % len(_PEOPLE)]
            engagers.append(
                RawEngager(
                    name=name,
                    profile_url=f"https://www.linkedin.com/in/{slug}",
                    headline=headline,
                    engagement_type=etype,
                    comment_text=comment,
                    raw={"mock": True},
                )
            )
        return engagers

    @staticmethod
    def _author(profile_url: str) -> str:
        slug = profile_url.rstrip("/").split("/")[-1].replace("-", " ").title()
        return slug or "Perfil Monitoreado"
