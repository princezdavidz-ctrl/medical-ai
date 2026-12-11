from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.audit import write_audit_event
from app.api.deps import get_current_context
from app.db.session import get_db
from app.models import AuditEvent
from app.models.clinical_taxonomy import ClinicalConcept
from app.models.knowledge import MedicalKnowledgeChunk, MedicalKnowledgeDocument, MedicalKnowledgeSource
from app.schemas.medical_knowledge import (
    ClinicalConceptRead,
    MedicalKnowledgeChunkRead,
    MedicalKnowledgeDocumentRead,
    MedicalKnowledgeDocumentSummary,
    MedicalKnowledgeSearchResponse,
    MedicalKnowledgeSearchResult,
)

router = APIRouter(prefix="/knowledge", tags=["medical knowledge base"])


def _current_document_filters(hospital_id: UUID, now: datetime):
    return (
        MedicalKnowledgeDocument.status == "approved",
        MedicalKnowledgeDocument.reviewed_by_user_id.is_not(None),
        MedicalKnowledgeDocument.reviewed_at.is_not(None),
        MedicalKnowledgeDocument.next_review_at.is_not(None),
        MedicalKnowledgeDocument.next_review_at > now,
        or_(MedicalKnowledgeDocument.effective_from.is_(None), MedicalKnowledgeDocument.effective_from <= now),
        or_(MedicalKnowledgeDocument.effective_to.is_(None), MedicalKnowledgeDocument.effective_to > now),
        MedicalKnowledgeSource.status == "active",
        or_(
            MedicalKnowledgeSource.scope == "global",
            and_(
                MedicalKnowledgeSource.scope == "hospital",
                MedicalKnowledgeSource.hospital_id == hospital_id,
            ),
        ),
    )


def _document_query(hospital_id: UUID, now: datetime):
    return (
        select(MedicalKnowledgeDocument)
        .join(MedicalKnowledgeSource, MedicalKnowledgeDocument.source_id == MedicalKnowledgeSource.id)
        .options(joinedload(MedicalKnowledgeDocument.source))
        .where(*_current_document_filters(hospital_id, now))
    )


def _summary(document: MedicalKnowledgeDocument) -> dict:
    source = document.source
    return {
        "id": document.id,
        "source_id": document.source_id,
        "title": document.title,
        "version": document.version,
        "content_type": document.content_type,
        "clinical_domain": document.clinical_domain,
        "summary": document.summary,
        "evidence_grade": document.evidence_grade,
        "publication_date": document.publication_date,
        "reviewed_at": document.reviewed_at,
        "next_review_at": document.next_review_at,
        "effective_from": document.effective_from,
        "effective_to": document.effective_to,
        "source": {
            "id": source.id,
            "scope": source.scope,
            "title": source.title,
            "publisher": source.publisher,
            "source_type": source.source_type,
            "canonical_url": source.canonical_url,
            "license_name": source.license_name,
            "license_reference": source.license_reference,
            "jurisdiction": source.jurisdiction,
            "language": source.language,
        },
    }


def _audit(db: Session, *, user_id: UUID, hospital_id: UUID, action: str,
           resource_id: str | None, metadata: dict) -> None:
    write_audit_event(
        db,
        hospital_id=hospital_id,
        actor_user_id=user_id,
        action=action,
        resource_type="medical_knowledge",
        resource_id=resource_id,
        metadata=metadata,
    )
    db.commit()


@router.get("/documents", response_model=list[MedicalKnowledgeDocumentSummary])
def list_approved_documents(
    clinical_domain: str | None = Query(default=None, min_length=2, max_length=100),
    content_type: str | None = Query(default=None, min_length=2, max_length=40),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    now = datetime.now(timezone.utc)
    statement = _document_query(hospital_id, now)
    if clinical_domain:
        statement = statement.where(MedicalKnowledgeDocument.clinical_domain == clinical_domain)
    if content_type:
        statement = statement.where(MedicalKnowledgeDocument.content_type == content_type)
    documents = db.scalars(
        statement.order_by(MedicalKnowledgeDocument.title.asc(), MedicalKnowledgeDocument.version.desc())
        .offset(offset).limit(limit)
    ).unique().all()
    _audit(db, user_id=user.id, hospital_id=hospital_id, action="knowledge.documents.list",
           resource_id=None, metadata={"result_count": len(documents), "offset": offset, "limit": limit})
    return [_summary(document) for document in documents]


@router.get("/documents/{document_id}", response_model=MedicalKnowledgeDocumentRead)
def read_approved_document(
    document_id: UUID,
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    now = datetime.now(timezone.utc)
    document = db.scalar(
        _document_query(hospital_id, now)
        .where(MedicalKnowledgeDocument.id == document_id)
    )
    if document is None:
        raise HTTPException(status_code=404, detail={"code": "approved_knowledge_document_not_found"})
    chunks = db.scalars(
        select(MedicalKnowledgeChunk)
        .where(MedicalKnowledgeChunk.document_id == document.id)
        .order_by(MedicalKnowledgeChunk.sequence.asc())
    ).all()
    _audit(db, user_id=user.id, hospital_id=hospital_id, action="knowledge.document.read",
           resource_id=str(document.id), metadata={"chunk_count": len(chunks), "version": document.version})
    return {
        **_summary(document),
        "chunks": [{
            "sequence": chunk.sequence,
            "content": chunk.content,
            "keywords": chunk.keywords or [],
            "metadata": chunk.metadata_json or {},
        } for chunk in chunks],
    }


@router.get("/search", response_model=MedicalKnowledgeSearchResponse)
def search_approved_knowledge(
    q: str = Query(min_length=2, max_length=200),
    clinical_domain: str | None = Query(default=None, min_length=2, max_length=100),
    limit: int = Query(default=20, ge=1, le=50),
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    normalized = " ".join(q.casefold().split())
    now = datetime.now(timezone.utc)
    text_pattern = f"%{normalized}%"
    chunk_match = select(MedicalKnowledgeChunk.id).where(
        MedicalKnowledgeChunk.document_id == MedicalKnowledgeDocument.id,
        MedicalKnowledgeChunk.content.ilike(text_pattern),
    ).exists()
    concept_match = select(ClinicalConcept.id).where(
        ClinicalConcept.document_id == MedicalKnowledgeDocument.id,
        or_(
            ClinicalConcept.normalized_term.ilike(text_pattern),
            ClinicalConcept.preferred_term.ilike(text_pattern),
            ClinicalConcept.code.ilike(text_pattern),
        ),
    ).exists()
    statement = _document_query(hospital_id, now).where(or_(
        MedicalKnowledgeDocument.title.ilike(text_pattern),
        MedicalKnowledgeDocument.summary.ilike(text_pattern),
        chunk_match,
        concept_match,
    ))
    if clinical_domain:
        statement = statement.where(MedicalKnowledgeDocument.clinical_domain == clinical_domain)
    documents = db.scalars(
        statement.order_by(MedicalKnowledgeDocument.title.asc()).limit(limit)
    ).unique().all()
    items = []
    for document in documents:
        matching_chunk = db.scalar(select(MedicalKnowledgeChunk).where(
            MedicalKnowledgeChunk.document_id == document.id,
            MedicalKnowledgeChunk.content.ilike(text_pattern),
        ).order_by(MedicalKnowledgeChunk.sequence.asc()).limit(1))
        matched_text = None
        if matching_chunk:
            content = matching_chunk.content
            index = content.casefold().find(normalized)
            start = max(0, index - 120)
            matched_text = content[start:min(len(content), index + len(normalized) + 180)].strip()
        items.append({"document": _summary(document), "matched_text": matched_text})
    _audit(db, user_id=user.id, hospital_id=hospital_id, action="knowledge.search",
           resource_id=None, metadata={"query_sha256": sha256(normalized.encode("utf-8")).hexdigest(),
                                       "result_count": len(items), "clinical_domain": clinical_domain})
    return {"query": q, "total": len(items), "items": items}


@router.get("/concepts", response_model=list[ClinicalConceptRead])
def search_approved_concepts(
    q: str = Query(min_length=2, max_length=200),
    concept_type: str | None = Query(default=None, min_length=2, max_length=32),
    limit: int = Query(default=25, ge=1, le=100),
    context=Depends(get_current_context),
    db: Session = Depends(get_db),
):
    user, hospital_id = context
    normalized = " ".join(q.casefold().split())
    now = datetime.now(timezone.utc)
    statement = (
        select(ClinicalConcept)
        .join(MedicalKnowledgeDocument, ClinicalConcept.document_id == MedicalKnowledgeDocument.id)
        .join(MedicalKnowledgeSource, MedicalKnowledgeDocument.source_id == MedicalKnowledgeSource.id)
        .where(
            *_current_document_filters(hospital_id, now),
            ClinicalConcept.normalized_term.ilike(f"%{normalized}%"),
        )
        .order_by(ClinicalConcept.preferred_term.asc())
        .limit(limit)
    )
    if concept_type:
        statement = statement.where(ClinicalConcept.concept_type == concept_type)
    concepts = db.scalars(statement).all()
    _audit(db, user_id=user.id, hospital_id=hospital_id, action="knowledge.concepts.search",
           resource_id=None, metadata={"query_sha256": sha256(normalized.encode("utf-8")).hexdigest(),
                                       "result_count": len(concepts), "concept_type": concept_type})
    return [{
        "id": item.id,
        "document_id": item.document_id,
        "concept_type": item.concept_type,
        "preferred_term": item.preferred_term,
        "definition": item.definition,
        "code_system": item.code_system,
        "code": item.code,
        "language": item.language,
    } for item in concepts]
