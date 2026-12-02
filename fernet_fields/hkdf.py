import base64

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.utils.encoding import force_bytes

# Identical constants to django-fernet-fields 0.5 — do not change.
info = b'django-fernet-fields'
salt = b'django-fernet-fields-hkdf-salt'


def derive_fernet_key(input_key):
    """Derive a 32-byte b64-encoded Fernet key from arbitrary input key."""
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=info,
    )
    return base64.urlsafe_b64encode(hkdf.derive(force_bytes(input_key)))
