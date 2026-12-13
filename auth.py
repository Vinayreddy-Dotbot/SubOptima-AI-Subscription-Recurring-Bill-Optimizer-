"""
Authentication module for Subscription & Recurring Bill Optimizer.
Uses PBKDF2-HMAC-SHA256 salted password hashing (zero external C-compiler dependencies).
"""

import hashlib
import os
from typing import Optional, Tuple


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    """Hashes a plaintext password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    if salt is None:
        salt = os.urandom(16)
    pwd_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"{salt.hex()}${pwd_hash.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifies a plaintext password against a stored salt$hash string."""
    try:
        salt_hex, hash_hex = stored_hash.split("$")
        salt = bytes.fromhex(salt_hex)
        expected = hash_password(password, salt)
        return expected == stored_hash
    except Exception:
        return False


def validate_credentials_format(username: str, password: str) -> Tuple[bool, str]:
    """Validates username and password rules during registration."""
    uname = (username or "").strip()
    if len(uname) < 3:
        return False, "Username must be at least 3 characters long."
    if not uname.replace("_", "").isalnum():
        return False, "Username may only contain letters, numbers, and underscores."
    if len(password or "") < 6:
        return False, "Password must be at least 6 characters long."
    return True, ""
