from __future__ import annotations

from fastapi import APIRouter, Depends

from ..controllers.knowledge_controller import KnowledgeController
from ..schemas.knowledge import (
    KnowledgeDetailOut,
    KnowledgeOut,
    KnowledgeSearchRequest,
    KnowledgeSearchResultOut,
    KnowledgeUploadRequest,
    ReindexResultOut,
)
from .deps import get_knowledge_controller

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.get("", response_model=list[KnowledgeOut])
def list_knowledge(ctrl: KnowledgeController = Depends(get_knowledge_controller)):
    return ctrl.list()


@router.get("/{document_id}", response_model=KnowledgeDetailOut)
def get_knowledge(
    document_id: str,
    ctrl: KnowledgeController = Depends(get_knowledge_controller),
):
    """One document with its full text, for reading it in the UI."""
    return ctrl.get(document_id)


@router.post("/upload", response_model=KnowledgeOut, status_code=201)
def upload_knowledge(
    body: KnowledgeUploadRequest,
    ctrl: KnowledgeController = Depends(get_knowledge_controller),
):
    return ctrl.upload(body)


@router.post("/search", response_model=KnowledgeSearchResultOut)
def search_knowledge(
    body: KnowledgeSearchRequest,
    ctrl: KnowledgeController = Depends(get_knowledge_controller),
):
    return ctrl.search(body)


@router.post("/reindex", response_model=ReindexResultOut)
def reindex_knowledge(ctrl: KnowledgeController = Depends(get_knowledge_controller)):
    """Re-embed every document of the workspace.

    Run this after changing EMBEDDING_PROVIDER / EMBEDDING_DIM: vectors from a
    different model cannot be compared with the new ones, so the old index is
    discarded and rebuilt from the stored document text.
    """
    return ctrl.reindex()
