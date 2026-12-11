# Phase 4.2 — Hospital integration registry and enablement governance

## Implemented scope

- Hospital-scoped registry with a unique integration key per hospital.
- Explicit capability allow-list for FHIR R4, HL7 v2, DICOMweb, SMS, email, push, payment, insurance claims and object storage.
- Registrations are disabled by default.
- Enabling a connector requires an opaque `vault://UUID` secret reference.
- The API never returns the secret reference or secret material; it exposes only whether a reference is configured.
- Hospital RLS, hospital-scoped queries, admin-role checks and append-only audit events protect configuration.
- Configuration changes increment a version and record the actor.
- The migration is explicit and follows the existing 0058 revision.

## API

- `GET /api/v1/integrations` — list this hospital's integrations (authorized administrators only).
- `POST /api/v1/integrations` — register a connector in disabled state.
- `PATCH /api/v1/integrations/{integration_id}` — update display name/secret reference or enable/disable.

## Security and scope boundaries

- Secret-manager lookup and partner connectivity are not implemented here. The opaque reference is a contract for a later vault adapter, not proof that a secret exists.
- A connector cannot be enabled without a vault reference, but reference existence/ownership still requires vault integration.
- No endpoint, credential, patient payload, or clinical record is stored in this registry.
- The registry does not initiate outbound network traffic. Disabled connectors remain inert.
- External patient-data exchange still requires consent/lawful basis, purpose limitation, minimum-necessary disclosure and verified partner acknowledgements.
- Offline hospital workflows remain independent of partner availability.

## Phase 5 verification

See `docs/TEST_REGISTER_PHASE_5_PHASE_4.md`; all checks remain deferred.
