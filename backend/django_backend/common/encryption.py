"""Field-level encryption for sensitive personal data (driver's license numbers, bank details).

Values are stored as Fernet tokens (AES-128-CBC with HMAC-SHA256), prefixed with "enc1:". Keys come from
FIELD_ENCRYPTION_KEY: one or more comma-separated secrets, newest first; older ones still decrypt, which
allows key rotation. Each secret is turned into a Fernet key with SHA-256, so any long random string works.

Encrypted fields cannot be searched, filtered or sorted in the database. Values written before encryption
was enabled are read as they are and encrypted the next time the row is saved (see the data migrations).
"""
import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models

PREFIX = 'enc1:'
_cipher = None


def _fernet_key(secret):
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())


def cipher():
    global _cipher
    if _cipher is None:
        secrets = [item.strip() for item in (settings.FIELD_ENCRYPTION_KEY or '').split(',') if item.strip()]
        if not secrets:
            raise ImproperlyConfigured('FIELD_ENCRYPTION_KEY must be set to store sensitive personal data.')
        _cipher = MultiFernet([Fernet(_fernet_key(secret)) for secret in secrets])
    return _cipher


def reset_cipher():
    """Forget the cached keys (tests that change FIELD_ENCRYPTION_KEY call this)."""
    global _cipher
    _cipher = None


def encrypt(text):
    if text is None or text == '' or str(text).startswith(PREFIX):
        return text
    return PREFIX + cipher().encrypt(str(text).encode()).decode()


def decrypt(value):
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value  # empty, or stored before encryption was enabled
    try:
        return cipher().decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken as exc:
        raise ImproperlyConfigured('An encrypted value could not be decrypted: FIELD_ENCRYPTION_KEY is wrong.') from exc


class EncryptedTextField(models.TextField):
    """Text stored encrypted; reads and writes plain text in Python."""

    def from_db_value(self, value, expression, connection):
        return decrypt(value)

    def get_prep_value(self, value):
        return encrypt(super().get_prep_value(value))


class EncryptedJSONField(models.TextField):
    """A JSON object stored encrypted; reads and writes Python dicts or lists."""

    def from_db_value(self, value, expression, connection):
        if value in (None, ''):
            return {}
        text = decrypt(value)
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return {}

    def to_python(self, value):
        if isinstance(value, (dict, list)) or value is None:
            return value
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return value

    def get_prep_value(self, value):
        if value is None:
            return None
        return encrypt(json.dumps(value, sort_keys=True))
