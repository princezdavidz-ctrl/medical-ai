"""Stable contracts for external healthcare and operational adapters.

Adapters must keep credentials and payload bytes outside application logs and must
verify partner acknowledgements before returning a receipt. This module deliberately
contains no transport, persistence, FHIR mapping, or secret-management implementation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
import re
from typing import Protocol


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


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

    def __post_init__(self) -> None:
        if self.checked_at.tzinfo is None:
            raise ValueError("timezone_required")
        if self.code is not None and (not self.code.strip() or len(self.code) > 80):
            raise ValueError("invalid_health_code")


@dataclass(frozen=True, slots=True)
class DeliveryRequest:
    """Reference-only delivery request; raw clinical payloads are never passed here."""

    hospital_id: str
    destination_id: str
    idempotency_key: str
    event_type: str
    payload_sha256: str
    encrypted_payload_ref: str

    def __post_init__(self) -> None:
        for name in (
            "hospital_id",
            "destination_id",
            "idempotency_key",
            "event_type",
            "encrypted_payload_ref",
        ):
            value = getattr(self, name)
            if not value.strip() or len(value) > 512:
                raise ValueError(f"invalid_{name}")
        if not _SHA256.fullmatch(self.payload_sha256):
            raise ValueError("invalid_payload_digest")


@dataclass(frozen=True, slots=True)
class PartnerAcknowledgement:
    """Receipt returned only after the adapter verifies the partner response."""

    reference: str
    verified_at: datetime
    verification_key_id: str

    def __post_init__(self) -> None:
        if not self.reference.strip() or len(self.reference) > 512:
            raise ValueError("invalid_acknowledgement_reference")
        if not self.verification_key_id.strip() or len(self.verification_key_id) > 160:
            raise ValueError("invalid_verification_key_id")
        if self.verified_at.tzinfo is None:
            raise ValueError("timezone_required")


class IntegrationAdapter(Protocol):
    """Minimum adapter contract; implementations own transport and verification."""

    capability: IntegrationCapability

    def health(self) -> AdapterHealth:
        """Return a bounded health state without exposing credentials or payloads."""
        ...

    def deliver(self, request: DeliveryRequest) -> PartnerAcknowledgement:
        """Deliver idempotently and return only a cryptographically verified receipt."""
        ...
