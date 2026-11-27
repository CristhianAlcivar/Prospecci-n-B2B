"""Carga el catálogo de productos (products.yaml) validándolo con pydantic.

Igual que ``YamlCommercialContext``, el caché se invalida por la fecha de
modificación del archivo: editar pesos o afinidades no exige reiniciar. A
diferencia de aquel, un archivo inválido NO se ignora en silencio: sin
catálogo válido no hay reglas comerciales, así que la primera carga falla con
un error claro. Si ya había un catálogo válido en memoria y una edición lo
rompe, se conserva el anterior y se registra el error (no se cae el servicio).
"""
from __future__ import annotations

import logging
import os
import threading

import yaml
from pydantic import ValidationError

from ...domain.services.product_catalog import ProductCatalog

logger = logging.getLogger("prospeccion.products")


class ProductCatalogError(RuntimeError):
    """El archivo de productos no existe o no es válido."""


def parse_product_catalog(data: object, source: str = "products.yaml") -> ProductCatalog:
    if not isinstance(data, dict):
        raise ProductCatalogError(f"{source}: se esperaba un mapa YAML en la raíz")
    try:
        return ProductCatalog.model_validate(data)
    except ValidationError as exc:
        lines = [
            f"  - {'.'.join(str(p) for p in e['loc']) or '(raíz)'}: {e['msg']}"
            for e in exc.errors()
        ]
        raise ProductCatalogError(f"{source} inválido:\n" + "\n".join(lines)) from exc


class YamlProductCatalog:
    def __init__(self, path: str) -> None:
        self._path = path
        self._cache: ProductCatalog | None = None
        self._loaded_mtime: float | None = None
        self._lock = threading.Lock()

    def get(self) -> ProductCatalog:
        try:
            mtime = os.path.getmtime(self._path)
        except OSError as exc:
            if self._cache is not None:
                return self._cache
            raise ProductCatalogError(f"No se encontró el catálogo de productos en {self._path}") from exc
        if self._cache is not None and mtime == self._loaded_mtime:
            return self._cache
        with self._lock:
            if self._cache is not None and mtime == self._loaded_mtime:
                return self._cache
            try:
                catalog = self._load()
            except ProductCatalogError:
                if self._cache is None:
                    raise
                logger.exception("products.yaml inválido; se conserva la versión anterior")
                self._loaded_mtime = mtime  # no reintentar en cada petición
                return self._cache
            self._cache, self._loaded_mtime = catalog, mtime
            return catalog

    def _load(self) -> ProductCatalog:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
        except yaml.YAMLError as exc:
            raise ProductCatalogError(f"{self._path} no es YAML válido: {exc}") from exc
        return parse_product_catalog(data, self._path)
