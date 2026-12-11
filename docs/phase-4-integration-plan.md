# Phase 4 — API integration and interoperability plan

## Goal

Connect the 40 hospital modules through governed internal APIs and approved external
partners while preserving hospital isolation, consent, auditability and full offline
operation. Phase 4 does not authorize clinical AI autonomy or production clinical use.

## Delivery sequence

| Milestone | Scope | Status |
|---|---|---|
| 4.1 | Provider-neutral adapter contracts and integration boundaries | **Implemented and merged — PR #89** |
| 4.2 | Integration registry, hospital enablement, secret references and capability policy | **Implemented and merged — PR #90** |
| 4.3 | Notification delivery adapters and verified callbacks | **Delivery boundary and retry policy implemented; provider worker, vault and callback wiring pending** |
| 4.4 | Encrypted document storage, malware scanning and vault verification | Planned |
| 4.5 | Laboratory and radiology partner interfaces (HL7/FHIR/DICOMweb) | Planned |
| 4.6 | Pharmacy, billing, SHA/private insurer and payment interfaces | Planned |
| 4.7 | Request-based HIE/FHIR exchange and inter-hospital transfer handover | Planned |
| 4.8 | Patient portal identity, OTP/MFA, appointment and secure communication integrations | Planned |
| 4.9 | Department workflows connected to central Medical AI through approved APIs | Planned |
| 4.10 | Offline/online reconciliation, observability and integration operations closeout | Planned |

## Non-negotiable controls

- Every connector is explicitly enabled per hospital and capability.
- Secrets are held by a secret manager and referenced by opaque identifiers; never stored
  in source code, ordinary configuration tables, logs or API responses.
- Every patient-data exchange requires authenticated recipient, consent/lawful basis,
  purpose limitation, minimum-necessary scope and an immutable audit event.
- External payloads are encrypted at rest and in transit; relational outbox records hold
  references and digests, not patient payload bytes.
- Idempotency, bounded retries, verified partner acknowledgements and replay protection
  are mandatory.
- Local workflows continue during network or partner outages. Offline synchronization
  remains ordered, conflict-aware and tenant-scoped.
- Clinical AI uses the shared central platform and approved capability gates. No module
  embeds a separate model or bypasses clinical review.
- FHIR/HL7/DICOM mappings are partner-profile-specific and cannot be activated before
  jurisdictional and clinical governance review.

## Phase 5

All security, interoperability, resilience, clinical safety, performance and user
acceptance checks are tracked in `docs/TEST_REGISTER_PHASE_5.md` and the Phase 4
supplement. They remain deferred to Phase 5.

## Phase 4.3 — Notification delivery boundary

- Added `app/integrations/notification_delivery.py` with channel-to-capability
  enforcement for SMS, email and push; disabled or mismatched connectors fail closed.
- Delivery plans carry only a hospital ID, recipient user ID, idempotency key,
  encrypted payload reference and SHA-256 digest. Provider adapters must resolve the
  recipient through their approved server-side directory; contact details and rendered
  notification text are not passed to the adapter contract.
- Added vault, adapter-resolver and callback-verifier protocols, plus bounded exponential
  retry scheduling and verified-acknowledgement reference handling.
- This is a safe integration boundary, not a live sender. No provider transport, secret
  resolver, encrypted payload vault, callback endpoint or background dispatch worker is
  enabled by this milestone. External delivery remains unavailable until those components
  are implemented and configured. In-app notifications continue to use the local system.
