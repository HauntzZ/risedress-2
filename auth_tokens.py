import base64
import hashlib
import json
import os

from cryptography.fernet import Fernet, InvalidToken


def _fernet():
    secret = os.environ.get("FLASK_SECRET_KEY", "")
    if not secret:
        raise RuntimeError("FLASK_SECRET_KEY belum dikonfigurasi.")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_auth_tokens(tokens):
    raw = json.dumps(tokens, separators=(",", ":")).encode("utf-8")
    return _fernet().encrypt(raw).decode("ascii")


def decrypt_auth_tokens(value):
    try:
        raw = _fernet().decrypt(value.encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid token payload")
        return data
    except (InvalidToken, ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        raise RuntimeError("Sesi autentikasi tidak valid. Silakan login kembali.") from None
