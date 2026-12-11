"""Provider-neutral HMAC callback authentication primitives.

This module authenticates the exact request bytes. It deliberately does not parse or
apply provider status updates; callers must persist an idempotent receipt and validate
the referenced delivery before changing notification state.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone


_MAX_CALLBACK_BYTES = 256 * 1024
_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_SIGNATURE = re.compile(r"^v1=([0-9a-f]{64})$")


class CallbackAuthenticationError(ValueError):
    """Callback failed authentication or freshness validation."""


@dataclass(frozen=True, slots=True)
class VerifiedNotificationCallback:
    """Non-sensitive metadata produced only after successful authentication."""

    provider_event_id: str
    received_at: datetime
    body_sha256: str
    timestamp: int


def callback_signature(secret: bytes, *, timestamp: int, event_id: str, body: bytes) -> str:
    """Return the canonical v1 HMAC signature; useful to provider adapter implementations."""
    _validate_inputs(secret=secret, timestamp=timestamp, event_id=event_id, body=body)
    message = str(timestamp).encode("ascii") + b"." + event_id.encode("ascii") + b"." + body
    digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return "v1=" + digest


def verify_notification_callback(
    *,
    secret: bytes,
    timestamp_header: str,
    event_id_header: str,
    signature_header: str,
    raw_body: bytes,
    now: datetime | None = None,
    tolerance_seconds: int = 300,
) -> VerifiedNotificationCallback:
    """Authenticate exact bytes and enforce a bounded timestamp window.

    Required headers are intentionally provider-neutral:
      X-Provider-Timestamp: Unix seconds
      X-Provider-Event-Id: stable provider event identifier
      X-Provider-Signature: v1=<lowercase hex HMAC-SHA256>

    Canonical signed bytes: timestamp + '.' + event_id + '.' + raw_body.
    """
    if not isinstance(timestamp_header, str) or not timestamp_header.isascii():
        raise CallbackAuthenticationError("callback_authentication_failed")
    if not timestamp_header.isdecimal() or len(timestamp_header) > 12:
        raise CallbackAuthenticationError("callback_authentication_failed")
    timestamp = int(timestamp_header)
    if not isinstance(event_id_header, str) or not _EVENT_ID.fullmatch(event_id_header):
        raise CallbackAuthenticationError("callback_authentication_failed")
    match = _SIGNATURE.fullmatch(signature_header) if isinstance(signature_header, str) else None
    if match is None:
        raise CallbackAuthenticationError("callback_authentication_failed")
    if not isinstance(raw_body, bytes) or len(raw_body) > _MAX_CALLBACK_BYTES:
        raise CallbackAuthenticationError("callback_payload_rejected")
    if not isinstance(secret, bytes) or len(secret) < 32:
        raise CallbackAuthenticationError("callback_authentication_unavailable")
    if not isinstance(tolerance_seconds, int) or not 1 <= tolerance_seconds <= 900:
        raise CallbackAuthenticationError("callback_policy_invalid")

    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise CallbackAuthenticationError("callback_clock_invalid")
    current_epoch = int(current.timestamp())
    if abs(current_epoch - timestamp) > tolerance_seconds:
        raise CallbackAuthenticationError("callback_timestamp_outside_window")

    expected = callback_signature(
        secret, timestamp=timestamp, event_id=event_id_header, body=raw_body
    )
    if not hmac.compare_digest(expected, signature_header):
        raise CallbackAuthenticationError("callback_authentication_failed")

    return VerifiedNotificationCallback(
        provider_event_id=event_id_header,
        received_at=current.astimezone(timezone.utc),
        body_sha256=hashlib.sha256(raw_body).hexdigest(),
        timestamp=timestamp,
    )


def _validate_inputs(*, secret: bytes, timestamp: int, event_id: str, body: bytes) -> None:
    if not isinstance(secret, bytes) or len(secret) < 32:
        raise ValueError("callback_secret_must_be_at_least_32_bytes")
    if not isinstance(timestamp, int) or timestamp < 0:
        raise ValueError("invalid_callback_timestamp")
    if not isinstance(event_id, str) or not _EVENT_ID.fullmatch(event_id):
        raise ValueError("invalid_callback_event_id")
    if not isinstance(body, bytes) or len(body) > _MAX_CALLBACK_BYTES:
        raise ValueError("invalid_callback_body")
