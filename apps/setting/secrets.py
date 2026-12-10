import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    if not settings.SECRET_KEY:
        raise ImproperlyConfigured("SECRET_KEY must be configured to encrypt SMTP credentials.")

    key_material = hashlib.sha256(
        ("deshdoor-smtp-password:" + settings.SECRET_KEY).encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def encrypt_secret(value):
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value):
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ImproperlyConfigured(
            "Stored SMTP credentials could not be decrypted. Check whether SECRET_KEY changed."
        ) from exc
