# Phase 3.39 — AI Medical Knowledge Base

## Objective
Provide hospital staff with a read-only, searchable library over the central governed medical knowledge repository. This is a user-facing discovery layer; it does not create a second knowledge store or bypass Phase 2 governance.

## API
All endpoints require an authenticated, active hospital membership and the selected hospital context.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/knowledge/documents` | List current approved documents with optional domain/content-type filters and bounded pagination |
| GET | `/api/v1/knowledge/documents/{document_id}` | Read one current approved document and its ordered content chunks |
| GET | `/api/v1/knowledge/search?q=...` | Search approved document titles, summaries, chunks and coded clinical concepts |
| GET | `/api/v1/knowledge/concepts?q=...` | Search approved clinical concepts and terminology codes |

## Governance and isolation
- Only documents with approved status, a recorded reviewer, a recorded review time and a future review deadline are visible.
- Effective dates are enforced; future and expired documents are excluded.
- Only active sources are visible.
- Global sources are shared read-only; hospital sources are visible only to their owning hospital.
- Every endpoint is scoped by the authenticated hospital context; no caller-supplied hospital identifier is accepted.
- Search audit events store a SHA-256 digest of the normalized query and result counts, never the raw search text.
- Document access audit events store resource/version metadata only.
- The module exposes no import, edit, approve, publish, retire or delete operation. Those actions remain in the trusted Phase 2 governance workflow.

## Safety boundary
This library is a reference-discovery tool, not a diagnostic or treatment workflow. It does not interpret patient data, recommend treatment, prescribe, order tests or activate AI capabilities. Content remains subject to source licensing, clinical review, freshness and jurisdiction requirements.

## Phase 5 verification
See `docs/TEST_REGISTER_PHASE_5.md` for the knowledge-base authorization, tenant-isolation, freshness, search, audit and privacy verification cases. Tests are intentionally deferred to Phase 5.
