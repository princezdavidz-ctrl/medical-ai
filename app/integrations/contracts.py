"""Stable contracts for external healthcare and operational adapters.

Adapters must keep credentials and payload bytes outside application logs and must
verify partner acknowledgements before returning a receipt. This module deliberately
contains no transport, persistence, FHIR mapping, or secret-management implementation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol


class IntegrationCapability(StrEnum):
    FHIR_R4 = "fhir_r4"
    HL7_V2 = "hl7_v2"
    DICOMWEB = "dicomweb"
    SMS = "sms"
    EMAIL = "email"
    PUSH = "push"
    PAYMENT = "payment"
    INSURANCE_CLAIMS = "insurance_claims"
    OBJECT_STORAGE = "object_storage"


class AdapterState(StrEnum):
    CONFIGURED = "configured"
    AVAILABLE = "available"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"


@dataclass(frozen=True, slots=True)
class AdapterHealth:
    state: AdapterState
    checked_at: datetime
    code: str | None = None


@dataclass(frozen=True, slots=True)
class DeliveryRequest:
    """Reference-only delivery request; raw clinical payloads are never passed here."""

    hospital_id: str
    destination_id: str
    idempotency_key: str
    event_type: str
    payload_sha256: str
    encrypted_payload_ref: str


@dataclass(frozen=True, slots=True)
class PartnerAcknowledgement:
    """Receipt returned only after the adapter verifies the partner response."""

    reference: str
    verified_at: datetime
    verification_key_id: str


class IntegrationAdapter(Protocol):
    """Minimum adapter contract; implementations own transport and verification."""

    capability: IntegrationCapability

    def health(self) -> AdapterHealth:
        """Return a bounded health state without exposing credentials or payloads."""

    def deliver(self, request: DeliveryRequest) -> PartnerAcknowledgement:
        """Deliver idempotently and return only a cryptographically verified receipt."""
