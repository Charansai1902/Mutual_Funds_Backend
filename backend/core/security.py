"""Security helpers for encryption, identifier masking, and log sanitization."""

import base64
import hashlib
import json
import re
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


SENSITIVE_KEYS = {
    "password",
    "token",
    "access",
    "refresh",
    "secret",
    "aadhaar",
    "aadhaar_number",
    "uid",
    "pan",
    "pan_number",
    "raw_text",
    "extracted_text",
    "phone",
    "phone_number",
    "address",
    "file_bytes",
}


@lru_cache(maxsize=4)
def _get_fernet(raw_key: str) -> Fernet:
    """Build a valid Fernet instance from a configured key or derive a 32-byte key."""
    key_bytes = raw_key.encode("utf-8")
    try:
        decoded = base64.urlsafe_b64decode(key_bytes)
        if len(decoded) == 32:
            return Fernet(key_bytes)
    except Exception:
        pass
    digest = hashlib.sha256(key_bytes).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def get_fernet() -> Fernet:
    """Return the active Fernet cipher using settings.KYC_ENCRYPTION_KEY."""
    configured = getattr(settings, "KYC_ENCRYPTION_KEY", "") or settings.SECRET_KEY
    return _get_fernet(configured)


def encrypt_bytes(data: bytes) -> bytes:
    """Encrypt raw bytes using Fernet symmetric authenticated encryption."""
    return get_fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    """Decrypt Fernet-encrypted bytes."""
    try:
        return get_fernet().decrypt(token)
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored data with configured encryption key.") from exc


def encrypt_text(value: str) -> str:
    """Encrypt a UTF-8 string and return a UTF-8 Fernet token."""
    if not value:
        return ""
    return encrypt_bytes(value.encode("utf-8")).decode("utf-8")


def decrypt_text(token: str) -> str:
    """Decrypt a UTF-8 Fernet token back to plaintext."""
    if not token:
        return ""
    return decrypt_bytes(token.encode("utf-8")).decode("utf-8")


def encrypt_json(payload: dict[str, Any]) -> str:
    """Serialize and encrypt a JSON-compatible dictionary."""
    return encrypt_text(json.dumps(payload, ensure_ascii=False))


def decrypt_json(token: str) -> dict[str, Any]:
    """Decrypt and parse an encrypted JSON dictionary."""
    if not token:
        return {}
    return json.loads(decrypt_text(token))


def mask_pan(pan: str) -> str:
    """Mask a 10-character PAN identifier, keeping only non-sensitive prefix/suffix."""
    cleaned = re.sub(r"\s+", "", pan or "").upper()
    if len(cleaned) != 10:
        return "**********" if cleaned else ""
    return f"{cleaned[:2]}******{cleaned[-2:]}"


def mask_aadhaar(aadhaar: str) -> str:
    """Mask an Aadhaar number, retaining only the last 4 digits as XXXX-XXXX-1234."""
    digits = re.sub(r"\D", "", aadhaar or "")
    if len(digits) < 4:
        return "XXXX-XXXX-XXXX" if digits else ""
    return f"XXXX-XXXX-{digits[-4:]}"


def mask_phone(phone: str) -> str:
    """Mask a phone number, keeping at most the last 4 digits."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) <= 4:
        return "****" if digits else ""
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def redact_sensitive_text(text: str) -> str:
    """Redact any PAN-like or 12-digit Aadhaar-like numbers from free text."""
    if not text:
        return ""
    redacted = re.sub(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", "[REDACTED_PAN]", text, flags=re.IGNORECASE)
    redacted = re.sub(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "[REDACTED_AADHAAR]", redacted)
    return redacted


def sanitize_metadata(data: Any) -> Any:
    """Recursively remove or redact sensitive keys/values before logging or auditing."""
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for key, value in data.items():
            key_lower = str(key).lower()
            if key_lower in SENSITIVE_KEYS or any(
                sensitive in key_lower for sensitive in ("password", "secret", "token", "aadhaar_num", "raw_ocr")
            ):
                cleaned[str(key)] = "[REDACTED]"
            else:
                cleaned[str(key)] = sanitize_metadata(value)
        return cleaned
    if isinstance(data, list):
        return [sanitize_metadata(item) for item in data]
    if isinstance(data, str):
        return redact_sensitive_text(data)
    return data
