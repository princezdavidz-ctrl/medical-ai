# Phase 3.40 — AI Workflow Automation

## Objective
Provide a hospital-scoped, auditable proposal and independent review workflow for low-risk administrative/operational improvements. The milestone establishes the approval boundary and event history; it does not execute workflows or clinical actions.

## Supported proposal categories
- Staffing review
- Supply review
- Facility maintenance review
- Appointment-capacity review
- Administrative-process review

Patient-specific, diagnostic, treatment, medication, triage, emergency-dispatch, bed-allocation and financial-transaction proposals are out of scope.

## API
All routes require the existing authenticated hospital context.
- POST `/api/v1/ai/workflows/proposals` — submit a bounded proposal.
- GET `/api/v1/ai/workflows/proposals` — list hospital proposals, optionally filtered by status.
- GET `/api/v1/ai/workflows/proposals/{id}` — retrieve proposal and current decision state.
- POST `/api/v1/ai/workflows/proposals/{id}/decision` — independent authorized reviewer approves or rejects with a reason.
- POST `/api/v1/ai/workflows/proposals/{id}/withdraw` — submitter withdraws a pending proposal.

## Governance
- Every event is appended to the existing hospital-scoped audit ledger; prior events are not updated.
- The reviewer must have an authorized hospital leadership/operations role and must differ from the submitter.
- All data is scoped to the authenticated hospital; no caller-supplied hospital ID is accepted.
- Proposal fields are bounded and obvious personal identifiers are rejected.
- Approval means permission for a human to take the proposal forward through existing hospital procedures. It is not an execution command.
- The API never calls downstream module APIs, changes schedules or inventory, assigns beds, sends messages, creates orders, or changes patient records.
- The proposal is marked `not_executed` regardless of approval outcome.
- The module does not invoke an AI model itself. AI-generated proposal production and central-AI capability governance remain separate integration work; this API accepts structured proposals for controlled review.

## Persistence
Uses the existing append-only `audit_events` ledger, so no schema migration is introduced. Proposal state is reconstructed from its creation event and latest decision event.

## Phase 5 verification
See `docs/TEST_REGISTER_PHASE_5.md` for authorization, tenant isolation, independent approval, state-transition, concurrency, identifier rejection and non-execution checks.
