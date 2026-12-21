"""Authentication service: registration, password policy, hashing, and login verification."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from werkzeug.security import check_password_hash, generate_password_hash

from app.security import sanitize_text
from config import DATASET_PROFILES
from database.database import DuplicateRecordError, create_user, get_user_by_email

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


class AuthValidationError(ValueError):
    """Raised when registration or profile fields fail validation."""

    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))


class InvalidCredentialsError(PermissionError):
    """Raised when login email or password is invalid."""


def validate_password_strength(password: str) -> str | None:
    """Return an error string if password does not meet security policy, else None."""
    if not password or len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must not exceed 128 characters."
    if not re.search(r"[A-Za-z]", password):
        return "Password must include at least one letter."
    if not re.search(r"\d", password):
        return "Password must include at least one number."
    return None


def register_new_user(
    payload: dict[str, Any],
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Validate inputs, hash password with scrypt, and persist new user."""
    errors: dict[str, str] = {}
    full_name = sanitize_text(payload.get("full_name"), max_length=100)
    email = sanitize_text(payload.get("email"), max_length=254).lower()
    password = str(payload.get("password") or "")
    confirm_password = payload.get("confirm_password")
    preferred_region = sanitize_text(payload.get("preferred_region") or "ames_iowa", max_length=64)

    if len(full_name) < 2:
        errors["full_name"] = "Full name must be at least 2 characters."

    if not email or not EMAIL_RE.match(email):
        errors["email"] = "Enter a valid email address."

    pw_error = validate_password_strength(password)
    if pw_error:
        errors["password"] = pw_error

    if confirm_password is not None and password != str(confirm_password):
        errors["confirm_password"] = "Passwords do not match."

    if preferred_region not in DATASET_PROFILES:
        preferred_region = "ames_iowa"

    if errors:
        raise AuthValidationError(errors)

    pw_hash = generate_password_hash(password, method="scrypt")
    try:
        return create_user(
            full_name=full_name,
            email=email,
            password_hash=pw_hash,
            preferred_region=preferred_region,
            db_path=db_path,
            database_url=database_url,
        )
    except (sqlite3.IntegrityError, DuplicateRecordError) as exc:
        raise AuthValidationError({"email": "An account with this email already exists."}) from exc


def authenticate_user(
    email: str,
    password: str,
    db_path: Path | None = None,
    database_url: str | None = None,
) -> dict[str, Any]:
    """Verify email and password against stored scrypt hash."""
    clean_email = sanitize_text(email, max_length=254).lower()
    raw_password = str(password or "")
    if not clean_email or not raw_password:
        raise InvalidCredentialsError("Email and password are required.")

    user = get_user_by_email(clean_email, db_path=db_path, database_url=database_url)
    if not user or not check_password_hash(user["password_hash"], raw_password):
        raise InvalidCredentialsError("Invalid email or password.")
    if not user.get("is_active"):
        raise InvalidCredentialsError("This user account is disabled.")

    return {
        "id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "role": user["role"],
        "preferred_region": user["preferred_region"],
        "created_at": user["created_at"],
    }
