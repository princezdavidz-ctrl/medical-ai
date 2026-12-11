from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MedicalKnowledgeSourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    scope: str
    title: str
    publisher: str
    source_type: str
    canonical_url: str | None
    license_name: str | None
    license_reference: str | None
    jurisdiction: str
    language: str


class MedicalKnowledgeDocumentSummary(BaseModel):
    id: UUID
    source_id: UUID
    title: str
    version: str
    content_type: str
    clinical_domain: str | None
    summary: str | None
    evidence_grade: str | None
    publication_date: date | None = None
    reviewed_at: datetime
    next_review_at: datetime
    effective_from: datetime | None
    effective_to: datetime | None
    source: MedicalKnowledgeSourceRead


class MedicalKnowledgeChunkRead(BaseModel):
    sequence: int
    content: str
    keywords: list[str]
    metadata: dict[str, Any]


class MedicalKnowledgeDocumentRead(MedicalKnowledgeDocumentSummary):
    chunks: list[MedicalKnowledgeChunkRead]


class MedicalKnowledgeSearchResult(BaseModel):
    document: MedicalKnowledgeDocumentSummary
    matched_text: str | None = None


class MedicalKnowledgeSearchResponse(BaseModel):
    query: str
    total: int
    items: list[MedicalKnowledgeSearchResult]


class ClinicalConceptRead(BaseModel):
    id: UUID
    document_id: UUID
    concept_type: str
    preferred_term: str
    definition: str | None
    code_system: str | None
    code: str | None
    language: str
