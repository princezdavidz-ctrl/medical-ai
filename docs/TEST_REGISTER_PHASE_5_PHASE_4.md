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

## Phase 4.3 — Notification delivery boundary
- [ ] Verify SMS, email and push channel-to-capability mapping; reject in-app and unknown external channels.
- [ ] Verify disabled connectors, wrong capability and missing secret references fail closed.
- [ ] Verify adapter requests contain only tenant/recipient references, idempotency key, event type, encrypted payload reference and digest; never rendered content or contact details.
- [ ] Verify encrypted payload vault enforces hospital isolation, encryption, retention and digest integrity.
- [ ] Verify recipient resolution is server-side and cannot be redirected by caller-supplied contact details.
- [ ] Verify adapter resolver validates secret ownership and does not expose credentials.
- [ ] Verify retry schedule is bounded, timezone-aware and capped; terminal failures do not retry.
- [ ] Verify callbacks reject invalid signatures, wrong integration/hospital, unknown delivery, stale timestamps and replayed event identifiers.
- [ ] Verify a notification is marked delivered only after a verified acknowledgement is durably committed.
- [ ] Verify worker crash/restart, concurrent claims, idempotent provider retry and dead-letter recovery.
- [ ] Verify patient consent, recipient channel preference and quiet-hours policy are rechecked at dispatch time.
- [ ] Verify sensitive notification templates cannot disclose patient details to external channels without independent approval and explicit consent scope.

- [ ] Verify worker refuses cross-hospital intent IDs under forced RLS and holds a row lock against concurrent dispatch.
- [ ] Verify inactive recipients, revoked hospital membership/portal links, opt-outs, quiet hours, invalid timezone and revoked/expired/mismatched consent prevent dispatch.
- [ ] Verify ambiguous zero-or-multiple enabled channel integrations fail closed.
- [ ] Verify vault or secret-resolver outage leaves the intent recoverable without falsely recording delivery.
- [ ] Verify worker records a verified acknowledgement and delivery attempt atomically with the delivered state.
- [ ] Verify retryable failures use bounded backoff, max-attempt exhaustion becomes terminal, and unexpected exceptions expose no provider text.
- [ ] Verify worker crash after provider acceptance is safe under the same provider idempotency key and stable vault reference.
- [ ] Verify scheduler concurrency, stale processing recovery, bounded provider timeouts and operational alerting before production activation.

## Phase 4.3 — Encrypted notification vault
- [ ] Verify notification vault remains disabled without explicit enablement and a dedicated keyring.
- [ ] Verify AES-256-GCM encryption, authenticated decryption, tamper detection and wrong-key rejection.
- [ ] Verify hospital ID and object purpose are bound as AEAD associated data; cross-hospital and cross-purpose reads fail.
- [ ] Verify filesystem root/tenant symlinks are rejected, directories use restrictive permissions, files use 0600, and non-regular/oversized files are rejected.
- [ ] Verify deterministic notification references are idempotent for identical payloads and reject changed content for the same intent.
- [ ] Verify notification payload SHA-256 is checked on read and corrupted or truncated envelopes fail closed.
- [ ] Verify integration secrets are stored as ciphertext only and can be resolved only with matching hospital and integration IDs.
- [ ] Verify key rotation supports decrypting objects under retained old key versions and encrypts new objects with the active version.
- [ ] Verify persistent-volume backup/restore, disk-full, permission, process-crash and offline recovery behavior.
- [ ] Verify production configuration rejects relative vault paths and never stores key material on the ciphertext volume.
- [ ] Verify external delivery rejects draft, retired, sensitive, wrong-channel, cross-hospital or dynamic-placeholder templates.


## Phase 4.3 — Signed callback authentication foundation
- [ ] Verify canonical HMAC-SHA256 v1 signatures over exact timestamp, event ID and raw request bytes.
- [ ] Verify one-byte body mutation, timestamp mutation, event-ID mutation and signature mutation are rejected.
- [ ] Verify constant-time signature comparison is used and malformed/uppercase/unsupported signature versions fail closed.
- [ ] Verify timestamps outside the configured tolerance, malformed timestamps and naive server clocks are rejected.
- [ ] Verify secrets shorter than 32 bytes, missing secrets and vault-resolution failures fail closed.
- [ ] Verify callback bodies over 256 KiB and invalid event identifiers are rejected before parsing.
- [ ] Verify receipt persistence enforces unique (hospital_id, integration_id, provider_event_id), idempotent duplicate handling and tenant RLS.
- [ ] Verify authenticated events cannot update deliveries unless integration capability/status, provider reference, intent tenant and permitted state transition all match.
- [ ] Verify raw callback bodies and PHI are not persisted in receipt metadata or logs; persist only bounded metadata and body digest.
- [ ] Verify replay, concurrent duplicate delivery, secret rotation and provider retry behavior end-to-end.


## Phase 4.3 — Durable callback receipts and replay protection
- [ ] Verify migration 0060 applies and rolls back cleanly; inspect forced RLS and unique composite key.
- [ ] Verify receipt inserts reject disabled, missing, cross-hospital and non-notification integrations.
- [ ] Verify duplicate event IDs return the original receipt without overwriting first-seen digest, type, reference or timestamp.
- [ ] Verify concurrent duplicate inserts create exactly one receipt under PostgreSQL.
- [ ] Verify only authenticated callback metadata is accepted; raw body and arbitrary payload fields are never stored.
- [ ] Verify event type, provider reference, digest and timestamp constraints reject malformed values.
- [ ] Verify receipt reads and writes are isolated by hospital RLS, including cross-tenant integration IDs.
- [ ] Verify receipt persistence failure rolls back safely and does not mutate notification intents.
- [ ] Verify no receipt is marked applied or a notification delivered before the separate state-transition milestone.


## Phase 4.3 — Receipt-to-delivery state transitions
- [ ] Verify migration 0061 upgrade, rollback, backfill and unique provider-reference index behavior.
- [ ] Verify duplicate provider references cannot map one callback to multiple delivery attempts within a hospital/integration.
- [ ] Verify callbacks match only the exact hospital, enabled integration, provider identity, provider reference and channel capability.
- [ ] Verify missing/unmatched references and disabled integrations are safely ignored with bounded disposition codes.
- [ ] Verify accepted → sent → delivered progression and terminal failed/bounced/delivered immutability.
- [ ] Verify late accepted/sent events cannot regress a later or terminal provider state.
- [ ] Verify duplicate same-state events are idempotent and do not create duplicate state-change audit events.
- [ ] Verify receipt state, attempt state and audit event commit or roll back atomically.
- [ ] Verify concurrent receipt processors serialize safely and forced RLS prevents cross-hospital mapping.
- [ ] Verify provider acceptance leaves the intent processing and only verified delivered callbacks mark it delivered.
- [ ] Verify failed/bounced callbacks mark only the latest attempt's intent failed; stale-attempt failures cannot overwrite a newer retry.
- [ ] Verify provider status on the attempt remains distinct from the dispatch intent status.

## Phase 4.3 — Signed callback ingress
- [ ] Verify unauthenticated public callback route accepts only valid HMAC-signed requests for active hospitals and enabled notification integrations.
- [ ] Verify the integration row lock prevents credential/status changes during secret resolution and receipt creation.
- [ ] Verify vault-disabled, missing secret, invalid vault reference and decryption errors fail closed without exposing details.
- [ ] Verify content type, declared length and streamed body limits are enforced before JSON parsing.
- [ ] Verify raw bytes are authenticated before JSON parsing and unknown envelope keys (including PHI) are rejected.
- [ ] Verify callback event metadata is persisted only after signature verification and transaction commits atomically.
- [ ] Verify duplicate requests return the existing receipt; same event ID with changed signed payload is rejected.
- [ ] Verify the endpoint never changes notification intent/delivery state and requires upstream production rate limiting and timeouts.


## Phase 4.3 — Scheduler and stale-work recovery
- [ ] Verify scheduler tick requires an aware timestamp, bounded batch size and bounded stale window.
- [ ] Verify every tick is scoped to one hospital and fails closed under missing/wrong PostgreSQL RLS context.
- [ ] Verify due queued/retry-scheduled intents are selected in deterministic due-time order and dispatch remains protected by the worker's row lock/idempotency key.
- [ ] Verify pending receipts are processed through the durable receipt processor and concurrent ticks cannot apply a receipt twice.
- [ ] Verify callback/dispatch exceptions are counted without logging provider response text, credentials, payloads or PHI.
- [ ] Verify accepted/sent attempts past the stale threshold are surfaced for reconciliation but are never automatically requeued or resent.
- [ ] Verify stale attempt detection excludes terminal provider states and completed/cancelled intents.
- [ ] Verify scheduler process restart, multiple scheduler instances, lock contention, bounded throughput and offline operation.
- [ ] Verify production scheduler configuration, per-hospital invocation, alerting, provider timeouts and operator reconciliation runbook.


## Phase 4.3 — Africa's Talking SMS adapter
- [ ] Verify secret JSON rejects unknown fields, malformed types, short API keys and invalid sender IDs and sandbox username mismatches.
- [ ] Verify only allow-listed HTTPS production/sandbox endpoints can be selected; reject arbitrary host URLs.
- [ ] Verify the adapter resolves credentials and message content only through the hospital-scoped encrypted vault.
- [ ] Verify recipient lookup is hospital-scoped and rejects malformed/non-E.164 phone numbers.
- [ ] Verify no API key, phone number, message body or raw provider response appears in logs, exceptions or persisted audit metadata.
- [ ] Verify TLS certificate validation, bounded timeout, response byte limit and strict JSON response schema.
- [ ] Verify only matching recipient + statusCode 100/101/102 + non-empty messageId produces an accepted acknowledgement.
- [ ] Verify provider rejection and malformed responses fail closed with bounded error codes.
- [ ] Verify timeout/connection-loss outcomes are not automatically retried due to possible remote acceptance.
- [ ] Verify accepted acknowledgement does not mark notification delivered; only authenticated callback processing may do so.
- [ ] Verify duplicate dispatch behavior, provider idempotency limitations, callback normalization and end-to-end status reconciliation with sandbox credentials.
- [ ] Verify dispatch worker commits a durable reservation before any network call, including adapters without provider request idempotency.
- [ ] Verify process crash after provider acceptance but before acknowledgement persistence leaves a durable reservation that is surfaced for reconciliation and is never automatically resent.


## Phase 4.3 — Durable pre-send reservation and uncertain outcomes
- [ ] Verify every provider call has a committed attempt reservation before network activity.
- [ ] Verify reservation and intent processing state commit atomically.
- [ ] Simulate a crash after reservation but before network call; scheduler must surface it and never resend.
- [ ] Simulate provider acceptance followed by crash before acknowledgement persistence; scheduler must require reconciliation.
- [ ] Verify acknowledgement updates the existing reservation rather than creating another attempt.
- [ ] Verify provider exceptions become outcome_unknown and do not schedule automatic retries.
- [ ] Verify only a reviewed reconciliation workflow can authorize a later retry.
- [ ] Verify cross-hospital reservation reads and updates are blocked by RLS.
- [ ] Verify stale submitting/unknown reservations are bounded and exclude terminal/cancelled intents.
- [ ] Verify legacy accepted attempts remain visible for reconciliation and are never resent automatically.


## Phase 4.3 — Africa's Talking callback security
- [ ] Verify provider delivery-report requests are never accepted by the generic HMAC v1 endpoint unless they carry a valid application-defined signature from a trusted signing gateway.
- [ ] Verify unsigned form callbacks cannot create authenticated provider receipts or mutate notification intents/delivery attempts.
- [ ] Verify any future bearer callback token is stored as a hash, high entropy, scoped to one hospital/integration, rotatable and rate-limited; token possession is not treated as provider-origin authentication.
- [ ] Verify callback IP allowlisting is defense-in-depth only and cannot independently authorize a clinical delivery-state transition.
- [ ] Verify normalized report fields are strictly allow-listed, bounded, and matched to a previously acknowledged provider reference within the same hospital/integration.
- [ ] Verify raw form bodies, phone numbers, message content, failure text and arbitrary provider fields are not persisted or logged.
- [ ] Require documented provider authentication or a trusted signing gateway before any callback can mark a message delivered.
