# SPDX-License-Identifier: MIT-0
"""Sanitization and safe identifier helpers."""

from __future__ import annotations

import math
import re
import unicodedata

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE = re.compile(r"\s+")


def sanitize_text(value: object, *, max_length: int) -> str:
    """Preserve international text while removing log-forging controls/newlines."""
    if value is None:
        return ""
    # Lone surrogates are valid JSON escapes but cannot be encoded as UTF-8 downstream.
    text = str(value).encode("utf-8", "replace").decode("utf-8")
    text = unicodedata.normalize("NFC", text)
    text = _CONTROL.sub("", text.replace("\r", " ").replace("\n", " "))
    return _WHITESPACE.sub(" ", text).strip()[:max_length]


def finite_number(value: object) -> float | None:
    """Convert an untrusted scalar to a finite float, or None when it is not one."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def bounded_score(value: object) -> float | None:
    """Drop an out-of-range score: it is informational and must not discard a finding."""
    number = finite_number(value)
    return number if number is not None and 0 <= number <= 100 else None


def mask_account_id(account_id: str | None) -> str:
    clean = re.sub(r"\D", "", account_id or "")
    return f"********{clean[-4:]}" if len(clean) >= 4 else "UNKNOWN"


def shorten_identifier(identifier: str | None, *, visible: int = 12) -> str:
    clean = sanitize_text(identifier, max_length=512)
    if not clean:
        return "UNKNOWN"
    tail = clean.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return tail if len(tail) <= visible else f"…{tail[-visible:]}"


def sanitize_resource_identifier(identifier: object) -> str | None:
    clean = sanitize_text(identifier, max_length=512)
    if not clean:
        return None
    # Retain only a short non-account-bearing suffix in the normalized object.
    return shorten_identifier(clean, visible=48)
