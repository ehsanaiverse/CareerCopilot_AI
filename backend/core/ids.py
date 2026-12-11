"""Shared helpers for validating identifiers coming from API clients."""

from __future__ import annotations

import uuid

from fastapi import HTTPException


def parse_uuid(value: str | uuid.UUID, field: str = "id") -> uuid.UUID:
    """Parse ``value`` as a UUID or raise HTTP 422 (instead of a 500 ValueError)."""
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=422, detail=f"Invalid {field}: must be a UUID") from None
