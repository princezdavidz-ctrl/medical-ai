# Medical AI Hospital System

A secure, multi-hospital platform for clinical care, hospital operations, and controlled health-information exchange.

## Delivery phases

1. **Phase 1 — Backend foundation:** database, identity, tenant isolation, authorization, audit and core clinical APIs.
2. **Phase 2 — Central medical AI:** hybrid local/hosted architecture with full offline operation, curated evidence retrieval, safety gates and clinician review.
3. **Phase 3 — Hospital modules:** 40 clinical, operational, portal and AI workflow modules implemented in the shared backend; Phase 5 verification remains pending.
4. **Phase 4 — API integrations:** internal module integration, external services and request-based hospital interoperability.
5. **Phase 5 — Testing:** security, clinical safety, integration, performance and user acceptance.

## Architecture

- Python 3.12+ and FastAPI
- PostgreSQL as the source of truth
- SQLAlchemy 2 and Alembic
- Redis for cache and background-work infrastructure
- Docker for reproducible local development
- HL7 FHIR R4, HL7 v2 and DICOMweb integrations are introduced only through reviewed partner profiles
- Modular monolith with hospital tenant isolation, role/department authorization and immutable audit trails

## Clinical safety

The AI is clinical decision support, not an autonomous clinician. It must communicate uncertainty, cite approved knowledge sources, flag emergency warning signs and require qualified professional review. It must not independently diagnose, prescribe, order treatment or authorize disclosure of patient records.

## Current development status

- Phase 3.40 AI Workflow Automation is merged to `main`.
- Phase 4.1 provider-neutral integration adapter contracts are merged (PR #89).
- Phase 4.2 hospital integration registry and per-hospital enablement governance are merged (PR #90).
- Phase 4.3 reference-only delivery boundary, consent-aware dispatch worker, encrypted local vault, provider-neutral HMAC callback ingress, durable idempotent receipts, receipt-to-delivery state transitions and a bounded tenant-scoped scheduler tick are implemented. The scheduler selects due work and pending receipts, and surfaces stale accepted provider attempts for reconciliation without automatically resending them. Africa's Talking SMS adapter and encrypted-vault resolver are implemented, but live sending is fail-closed because the current provider endpoint lacks crash-safe request idempotency; a durable pre-send reservation/reconciliation workflow is required first. Live credential provisioning, phone-number resolver wiring, callback normalization, email/push adapters, an external scheduler deployment and operational monitoring remain pending. The AES-GCM local vault remains disabled until separately configured.
- Phase 5 verification has not yet been run; see `docs/TEST_REGISTER_PHASE_5.md` and `docs/TEST_REGISTER_PHASE_5_PHASE_4.md`.
- No production deployment or clinical-use approval is implied.


Notification dispatch now commits a durable attempt reservation before provider network
activity. Ambiguous provider outcomes remain in reconciliation rather than being
automatically retried, preventing crash-induced duplicate patient notifications.
