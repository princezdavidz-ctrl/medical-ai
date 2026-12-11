# Phase 4.1 — Integration foundation and adapter contracts

## Objective

Establish a provider-neutral boundary before connecting hospital modules to external
systems. This prevents individual modules from embedding vendor-specific HTTP clients,
credentials, retry behavior, or partner acknowledgement rules.

## Implemented in this milestone

- Added `app.integrations.contracts` with a controlled capability vocabulary for FHIR R4,
  HL7 v2, DICOMweb, messaging, payments, insurance claims and encrypted object storage.
- Added explicit adapter health states.
- Added a reference-only delivery request containing hospital/destination scope,
  idempotency key, event type, SHA-256 digest and encrypted payload reference. Raw patient
  data and credentials are not accepted by the contract.
- Added a partner acknowledgement contract that represents a verified receipt, including
  verification time and key identifier.
- Defined a synchronous provider-neutral adapter protocol. Transport implementations
  remain separate and must not claim delivery without verifying a partner acknowledgement.

## Safety and scope boundaries

- This is an adapter contract, not a live connector. No partner endpoint, credential,
  signing key, or external service has been configured.
- No FHIR resource mapping or patient identity matching is enabled in this milestone.
  Those require explicit partner profiles, jurisdictional rules, and reviewed mappings.
- No patient record is transmitted or disclosed by these contracts.
- Adapter implementations must use the existing durable outbox for retries and must
  preserve hospital isolation and idempotency.
- Clinical AI remains clinical decision support only; integrations cannot authorize
  diagnosis, prescribing, orders, or disclosure.
- The offline-first design remains mandatory. An unavailable external partner must not
  disable local hospital workflows or cause silent data loss.

## Next integration sequence

1. Integration registry, secret references and per-hospital enablement governance.
2. Notifications provider adapter with verified delivery callbacks.
3. Encrypted document/object-storage adapter and malware scanning.
4. Laboratory and radiology partner interfaces (LOINC/SNOMED, HL7/FHIR, DICOMweb)
   using approved partner implementation guides.
5. Pharmacy, billing, SHA/private insurer and payment integrations.
6. Request-based HIE/FHIR exchange and transfer handover, with consent and recipient
   authorization enforced before disclosure.
7. Connect departmental workflows to central AI capabilities through approved APIs.

## Phase 5 verification

See `docs/TEST_REGISTER_PHASE_5_PHASE_4.md`. All integration tests remain deferred to
the dedicated Phase 5 campaign.
