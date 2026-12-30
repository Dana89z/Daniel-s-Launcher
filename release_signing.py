import base64
import os

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

DEFAULT_KEY_PATH = os.path.join(os.path.expanduser("~"), ".daniels_launcher", "release_signing_key.pem")
MANIFEST_FIELDS = ("version", "url", "sha256", "size")


def manifest_message(manifest):
    parts = [str(manifest.get(k, "")).strip() for k in MANIFEST_FIELDS]
    return ("DanielsLauncher-manifest-v1\n" + "\n".join(parts)).encode("utf-8")


def verify_manifest(manifest, public_key_hex):
    if not public_key_hex or not isinstance(manifest, dict):
        return False
    try:
        pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        sig = base64.b64decode(str(manifest.get("signature") or ""), validate=True)
        pub.verify(sig, manifest_message(manifest))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def load_or_create_private_key(path=DEFAULT_KEY_PATH, create=False):
    if os.path.isfile(path):
        with open(path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)
    if not create:
        raise FileNotFoundError(f"Signing key not found: {path}")
    key = Ed25519PrivateKey.generate()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    with open(path, "wb") as f:
        f.write(pem)
    return key


def public_key_hex(private_key):
    raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return raw.hex()


def sign_manifest(manifest, private_key):
    signed = {k: manifest[k] for k in MANIFEST_FIELDS}
    signed["signature"] = base64.b64encode(private_key.sign(manifest_message(signed))).decode("ascii")
    return signed
