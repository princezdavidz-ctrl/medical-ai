# Phase 4 — Test register supplement

These checks are planned for Phase 5. They are not represented as executed or passed.

## Adapter contract and governance
- [ ] Reject malformed SHA-256 digests and blank identity/idempotency fields at every concrete adapter boundary.
- [ ] Verify adapter health responses never expose credentials, raw payloads, patient identifiers or exception text.
- [ ] Confirm adapter capability allow-lists and per-hospital enablement are enforced.
- [ ] Confirm disabled/unconfigured adapters fail closed without network activity.
- [ ] Verify secret references resolve only for the intended hospital and service identity.
- [ ] Verify secret rotation, revocation, missing-secret and expired-credential behavior.

## Delivery and acknowledgement
- [ ] Verify idempotent retries reuse the same key and cannot deliver a different payload digest.
- [ ] Verify only cryptographically verified partner acknowledgements complete an outbox item.
- [ ] Verify invalid signatures, unknown keys, replayed acknowledgements and wrong destinations are rejected.
- [ ] Verify retry limits, backoff, dead-letter handling and operator recovery.
- [ ] Verify timeouts and partner outages do not block local clinical workflows.
- [ ] Verify no delivery is reported before partner acknowledgement is durably recorded.

## Interoperability and privacy
- [ ] FHIR R4 profile conformance and version negotiation against each named partner implementation guide.
- [ ] HL7 v2 message validation, acknowledgement handling and duplicate/replay behavior.
- [ ] DICOMweb authorization, study/series/instance identity and image integrity.
- [ ] Consent, purpose limitation, minimum-necessary disclosure and recipient authorization.
- [ ] Patient identity matching, duplicate candidates and human-reviewed reconciliation; no automatic merge.
- [ ] Cross-hospital isolation, tenant substitution, access audit and disclosure history.
- [ ] Offline queueing, encrypted payload references, ordered replay, conflict handling and reconnect reconciliation.
- [ ] Ensure external connector failure never triggers hosted AI fallback or sends patient context to hosted providers.
- [ ] Clinical review confirms external results are not silently treated as verified diagnoses or treatment instructions.


## Phase 4.2 — Integration registry and enablement
- [ ] Verify only authorized hospital administrators can list/register/update connectors.
- [ ] Verify integration keys are unique within a hospital but may be reused by another hospital.
- [ ] Verify RLS and API tenant scoping prevent cross-hospital reads, updates and identifier substitution.
- [ ] Verify every new integration is disabled by default and cannot be enabled without an opaque vault reference.
- [ ] Verify plaintext secrets and opaque secret references never appear in API responses or audit metadata.
- [ ] Verify malformed vault references, unknown capabilities, invalid keys and oversized names are rejected.
- [ ] Verify disabled integrations cause no network activity and do not affect offline workflows.
- [ ] Verify configuration changes increment versions and append actor-attributed audit events.
- [ ] Verify duplicate concurrent registrations return a conflict and do not create duplicate records.
- [ ] Verify registry migration upgrade/downgrade, RLS policy and least-privileged DB role behavior.
- [ ] Verify secret reference ownership and existence when the future vault adapter is connected; registry acceptance alone is not proof of secret existence.
