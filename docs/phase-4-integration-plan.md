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
| 4.3 | Notification delivery adapters and verified callbacks | **Reference-only delivery boundary and consent-aware dispatch worker implemented; concrete providers, callback endpoint and scheduler wiring pending** |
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
  enabled by the initial delivery-boundary milestone. The encrypted vault is implemented
  in the follow-up milestone below; external delivery remains unavailable until provider
  transport, callback verification and scheduling are implemented. In-app notifications
  continue to use the local system.

### Phase 4.3 dispatch worker

- Added `app/integrations/notification_worker.py`, an injectable worker function for one
  due external notification. The caller must establish the hospital RLS context.
- The worker locks the hospital-scoped intent, rechecks recipient activity, channel opt-in,
  quiet hours, current patient consent and consent channel scope, then requires exactly one
  enabled integration for the requested channel.
- The encrypted payload store and secret-aware adapter resolver are injected dependencies.
  Provider adapters receive only the reference-only delivery contract. Provider calls must
  enforce bounded network timeouts and idempotency using the intent key.
- A verified adapter acknowledgement is recorded with the delivery attempt and event in
  the same database commit that changes the intent to delivered. Retryable provider errors
  use bounded backoff; unexpected provider errors fail closed without exposing exception text.
- This worker is callable but is not yet scheduled or exposed as an API. The encrypted
  vault and secret storage are implemented below; provider SDK and asynchronous callback
  endpoint remain unconfigured.

### Phase 4.3 — Encrypted local vault and secret resolution

- Added `app/integrations/secure_vault.py`, an offline-capable AES-256-GCM filesystem vault.
  Every object is authenticated with hospital ID, object ID and purpose as associated data;
  a reference copied from another hospital cannot decrypt the object.
- Notification payload references are deterministic per hospital/intent so a worker retry
  reuses the same encrypted object and detects changed-content conflicts. The vault returns
  a SHA-256 digest and verifies it again when a payload is read.
- Integration secrets can be stored and resolved through opaque `vault://UUID` references.
  Secret bytes are never returned by integration registry APIs or written to relational rows.
- Added a dedicated notification-vault keyring, active key version and storage path settings.
  The vault is disabled by default and fails closed unless explicitly enabled and supplied
  a dedicated 32-byte AES keyring.
- The worker now requires a published, hospital-scoped, channel-matched operational template
  before any external delivery attempt. Sensitive and draft/retired templates are blocked, and dynamic placeholders are rejected by default so external templates cannot interpolate patient-specific fields.
- Deployment requirements: use a durable persistent volume with restrictive filesystem
  permissions; mount it only to trusted application workers; inject the keyring from a
  separate deployment secret manager; back up keys separately from ciphertext. Production
  requires an absolute persistent-volume path. This local filesystem backend is for a
  single-node/offline deployment and must not be activated across multiple instances with
  uncoordinated volumes. A shared object-store/HSM backend remains future work.
- No provider SDK, real provider credential provisioning, signed callback endpoint or
  background scheduler is activated by this change.


### Phase 4.3 — Signed callback authentication foundation

- Added `app/integrations/notification_callbacks.py` with a provider-neutral HMAC-SHA256 v1
  contract over the exact raw request body, Unix timestamp and stable provider event ID.
- Verification uses constant-time signature comparison, a bounded freshness window,
  minimum 256-bit shared secrets, strict header/event-ID validation and a 256 KiB body cap.
  The verifier returns only event identity, receipt time and a SHA-256 body digest.
- This is an authentication primitive, not a live callback endpoint. No provider-specific
  webhook is exposed, no callback payload is persisted, and no notification intent is
  changed by this module. A future endpoint must resolve the secret from the hospital-
  scoped encrypted vault, verify integration capability/status, persist a unique
  (hospital, integration, provider-event) receipt transactionally, and only then apply
  an allowed state transition to the matching provider reference. Duplicate event IDs
  must be treated idempotently; invalid signatures and replayed/stale events must fail closed.
- No provider callback integration is activated. Phase 5 must verify signature vectors,
  raw-body mutation, stale/future timestamps, event-ID validation, size limits, secret
  rotation, duplicate event persistence, tenant isolation and state-transition rules.


### Phase 4.3 — Durable provider callback receipts

- Added migration `0060_notification_provider_receipts` and the
  `NotificationProviderReceipt` model. Receipts are protected by forced PostgreSQL RLS
  and a unique key on hospital, integration and provider event ID.
- Added `app/integrations/notification_receipts.py`. It accepts only a previously verified
  callback metadata object (never raw request bytes), requires an enabled hospital-scoped
  SMS/email/push integration, and stores a bounded event type, optional provider reference,
  signed timestamp and body digest.
- PostgreSQL `ON CONFLICT DO NOTHING` makes concurrent retries idempotent; the original
  receipt is returned without overwriting its first authenticated metadata.
- Receipts begin in `received`. This milestone deliberately does not map provider events
  onto notification intents or mark messages delivered. That requires a separately reviewed
  provider-reference-to-delivery association and strict state-transition service. No public
  webhook endpoint or scheduler is activated; callers must establish hospital RLS context
  and authenticate the raw request before invoking receipt persistence.
- Raw callback bodies, arbitrary provider payloads and PHI are not accepted or persisted.


### Phase 4.3 — Provider receipt-to-delivery state transitions

- Added `app/integrations/notification_receipt_processor.py` to apply only durable,
  authenticated receipts. It locks the receipt, hospital integration, matching delivery
  attempt and notification intent under the caller-established hospital RLS context.
- Delivery attempts now retain their originating integration and a separate provider
  lifecycle state. Provider references are unique within hospital + integration scope;
  existing successful attempts are backfilled where their provider key matches a registered
  integration.
- Receipt processing requires an enabled SMS/email/push integration, exact provider
  reference match, provider identity match and channel/capability match. Missing or
  ambiguous/unmatched associations fail closed and are recorded as ignored with a bounded
  reason code.
- Allowed progression is accepted → sent → delivered. Failed and bounced are terminal;
  delivered is terminal; stale, contradictory and regressive callbacks cannot overwrite a
  terminal or later state. Repeated same-state events are idempotently applied without
  duplicate state-change events.
- Processing state, attempt state, intent terminal outcome and audit event are committed
  in one caller-owned transaction. Dispatch acceptance now leaves the intent in
  `processing`; only a verified delivered callback marks it delivered. A failed/bounced
  callback marks the intent failed only when it belongs to the latest attempt. A late
  delivery confirmation from any valid attempt may still complete the intent. Provider
  status on the delivery attempt remains the authoritative external lifecycle field.
- The processor does not accept raw callback bytes and is not yet scheduled or exposed as
  an API.
- Migration `0061_notification_delivery_state_transitions` adds integration association,
  provider lifecycle status, unique provider-reference mapping, safe receipt disposition
  notes and the provider update event type. Phase 5 must verify upgrade/backfill/rollback,
  duplicate references, ordering, terminal-state immutability, concurrency, RLS and audit
  atomicity.

### Phase 4.3 — Signed callback ingress endpoint

- Added `POST /api/v1/notification-callbacks/{hospital_id}/{integration_id}`. This is a
  public server-to-server endpoint authenticated by the integration's hospital-scoped
  secret resolved from the encrypted local vault; it does not use staff bearer tokens.
- The endpoint establishes the hospital RLS context, locks and checks the active hospital
  integration, enforces JSON content type and a streamed 256 KiB request limit, verifies
  the exact raw bytes and signed timestamp/event ID, then accepts only the normalized
  `event_type` and opaque `provider_reference` envelope.
- It persists through the idempotent receipt service. Duplicate event IDs return the
  original receipt; changed signed payloads using an existing event ID are rejected.
  It never stores raw request bodies or updates notification intents.
- The endpoint fails closed if the vault is disabled, the secret cannot be resolved,
  the integration is disabled, or authentication fails. It is not a provider-specific
  adapter: each provider must normalize its webhook into the documented envelope and
  canonical HMAC v1 signing contract before delivery.
- Production deployment must apply edge/WAF rate limits, request timeouts and abuse
  monitoring to this public endpoint. The callback receipt remains in `received` until
  a separately reviewed provider-reference mapping and state-transition worker is added.


### Phase 4.3 — Bounded scheduler and stale-work recovery

- Added `app/integrations/notification_scheduler.py` as a bounded scheduler tick, not an
  always-on in-process timer. A host scheduler invokes it for one hospital at a time after
  establishing `app.current_hospital_id` on the same database connection.
- Each tick selects due queued/retry-scheduled intents and pending authenticated provider
  receipts in bounded batches, then delegates to the existing row-locking dispatch and
  receipt-processing services. Callback transaction boundaries remain owned by those
  services; errors are counted without logging provider exception text.
- The scheduler detects accepted/sent provider attempts that remain unresolved beyond a
  configurable age and returns their attempt IDs for operational reconciliation.
- Stale accepted attempts are deliberately **not** reset to queued and are never resent
  automatically. An operator/provider reconciliation workflow must establish the remote
  outcome before any retry decision, preventing duplicate patient messages.
- This module does not create a global cross-hospital query, background thread, provider
  transport, or deployment schedule. Production activation still requires an external
  scheduler, one-tenant-per-tick invocation, bounded worker timeouts, alert routing and
  Phase 5 concurrency/restart/RLS testing.


### Phase 4.3 — Africa's Talking SMS provider adapter

- Added `app/integrations/providers/africastalking_sms.py` for the Africa's Talking
  Messaging API, using HTTPS with the platform's default certificate validation, a
  bounded request timeout, strict response-size/schema checks and normalized provider
  acknowledgement references.
- Added `AfricaTalkingSmsConfig` with allow-listed production/sandbox endpoints;
  credentials are supplied as JSON bytes decrypted from the hospital-scoped AES-GCM
  vault. API keys are never accepted from request data or written to logs.
- Added `africastalking_resolver.py` to resolve the integration secret and encrypted
  notification body from the vault and inject an approved recipient phone resolver.
  The adapter receives only the recipient user ID and encrypted payload reference from
  the dispatch contract; phone number resolution remains an explicit hospital-controlled
  dependency.
- Only a matching recipient response with provider status code 100, 101 or 102 and a non-empty
  message ID is treated as accepted. The acknowledgement is authenticated by the
  TLS-protected provider endpoint; it is not a delivery receipt. Final delivery still
  requires the separately authenticated callback workflow.
- Network timeouts and connection failures are classified as unknown remote outcome and
  are not automatically retried, because the provider may have accepted the SMS before
  the connection failed. This avoids duplicate patient messages.
- This adapter does not yet include a phone-number administration API, live credential
  provisioning workflow, callback normalizer endpoint, or delivery guarantee. Production
  enablement requires a verified sender ID/account, E.164 recipient resolver, encrypted
  vault provisioning, provider webhook configuration and Phase 5 testing.

- Africa's Talking's legacy SMS send endpoint does not provide a request idempotency key.
  The adapter therefore declares `supports_idempotency = False`, and the dispatch worker
  now fails closed for any adapter without crash-safe idempotency support. The adapter
  contract is implemented but **live sending is intentionally blocked** until a durable
  pre-send reservation and uncertain-outcome reconciliation workflow is merged.
- The legacy endpoint uses form-encoded requests. Recipient response codes 100 (processed),
  101 (sent) and 102 (queued) are treated as accepted API acknowledgements only; none is
  a handset delivery receipt. Sandbox credentials must use the provider's sandbox username.


### Phase 4.3 — Durable notification send reservations

- The worker commits a hospital-scoped delivery-attempt reservation and processing
  state before making any provider network request.
- Delivery attempts now distinguish `submitting` and `outcome_unknown` from
  provider-accepted and known failure outcomes.
- Generic provider exceptions are treated conservatively as ambiguous remote outcomes.
  The attempt remains reserved, the intent remains processing, and no automatic retry
  is scheduled. Provider-specific proof of non-acceptance is required before retry.
- A verified acknowledgement updates the existing reservation with its provider
  reference and accepted status; it does not create a second attempt.
- The bounded scheduler surfaces stale submitting/unknown reservations alongside
  accepted-but-unresolved attempts. It never resets these intents to queued or resends.
- Provider lookup, automated reconciliation and operator-authorized resend remain
  separate future work. The Africa's Talking adapter can pass the prior idempotency
  gate, but production sending still requires callback normalization/authentication,
  operational controls and Phase 5 verification.


### Phase 4.3 — Africa's Talking delivery-report security boundary

- Africa's Talking supports a dashboard-configured SMS delivery-report callback URL.
  The reviewed callback material describes provider POST callbacks, while the available
  technical examples describe form-encoded report fields such as message ID, status,
  phone number, network code, failure reason and retry count.
- The reviewed public material does not establish a provider-signed HMAC/JWS contract
  for these delivery reports. The existing generic callback endpoint requires the
  application's canonical HMAC v1 signature and must not be weakened or bypassed to
  accept an unsigned provider form.
- Until Africa's Talking documents a verifiable callback-authentication mechanism or
  a separately trusted ingress service authenticates the provider before signing a
  normalized event, delivery reports must not be treated as authenticated receipts.
- A random callback URL token may be used only as a bearer capability / supplemental
  abuse control; it is not proof that the request originated from Africa's Talking.
  IP allowlisting alone is likewise insufficient for a clinical delivery-state change.
- No unsigned report may update a notification intent, mark a message delivered, or
  enter the authenticated `NotificationProviderReceipt` table. A future provider
  adapter may retain a minimal, explicitly untrusted observation for operator review,
  but only after a separate privacy and threat-model review.
- This boundary is intentionally fail-closed. Provider callback security, provider
  event normalization, delivery reconciliation and live SMS activation remain pending.
