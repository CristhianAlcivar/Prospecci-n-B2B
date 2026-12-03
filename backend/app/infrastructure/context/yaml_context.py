"""Loads the CAG commercial context from YAML and caches it in memory.

The cache is invalidated by the file's mtime rather than held for the life of
the process. Editing the ICP or a constraint is the normal way a salesperson
tunes this system, and needing a container restart to see the change turned a
30-second edit into an ops task — so it stopped being done.
"""
from __future__ import annotations

import logging
import os

import yaml

from ...application.dto.context import CommercialContext, ExistingClient
from ...application.ports.context import CommercialContextPort

logger = logging.getLogger("prospeccion.context")


class YamlCommercialContext(CommercialContextPort):
    def __init__(self, path: str) -> None:
        self._path = path
        self._cache: CommercialContext | None = None
        self._loaded_mtime: float | None = None

    def get(self) -> CommercialContext:
        mtime = self._mtime()
        if self._cache is None or mtime != self._loaded_mtime:
            self._cache = self._load()
            self._loaded_mtime = mtime
        return self._cache

    def _mtime(self) -> float | None:
        """File mtime, or None when it is missing/unreadable.

        None is a stable sentinel: a missing file keeps comparing equal to the
        previous None, so we parse the empty context once instead of retrying
        on every single prompt.
        """
        try:
            return os.path.getmtime(self._path)
        except OSError:
            return None

    def _load(self) -> CommercialContext:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = yaml.safe_load(fh) or {}
        except FileNotFoundError:
            logger.warning(
                "CAG context not found at %s; prompts will run without it", self._path
            )
            data = {}
        except yaml.YAMLError:
            # A malformed edit must not take the pipeline down, but it must
            # not silently blank the ICP either — say so loudly.
            logger.exception("CAG context at %s is not valid YAML; ignoring it", self._path)
            data = {}

        def clean(value: str) -> str:
            return " ".join((value or "").split())

        def str_list(key: str) -> list[str]:
            return [str(v).strip() for v in (data.get(key) or []) if str(v).strip()]

        return CommercialContext(
            brand_tone=clean(data.get("brand_tone", "")),
            icp=clean(data.get("icp", "")),
            icp_keywords=str_list("icp_keywords"),
            offer=clean(data.get("offer", "")),
            constraints=str_list("constraints"),
            scoring_rules=dict(data.get("scoring_rules", {}) or {}),
            languages=str_list("languages") or ["es"],
            differentiators=str_list("differentiators"),
            disqualifiers=str_list("disqualifiers"),
            existing_clients=_existing_clients(data.get("clientes_actuales")),
        )


def _existing_clients(raw) -> list[ExistingClient]:
    """``clientes_actuales``: each item is a name, or a mapping with
    ``nombre`` / ``ruc`` / ``dominio`` (English keys accepted too)."""
    out: list[ExistingClient] = []
    for item in raw or []:
        if isinstance(item, dict):
            name = str(item.get("nombre") or item.get("name") or "").strip()
            ruc = str(item.get("ruc") or "").strip() or None
            domain = str(item.get("dominio") or item.get("domain") or "").strip() or None
        else:
            name, ruc, domain = str(item or "").strip(), None, None
        if name or ruc or domain:
            out.append(ExistingClient(name=name, ruc=ruc, domain=domain))
    return out
