"""Sign in with Apple, for the iPhone app.

The app asks Apple to sign the person in and gets back an identity token: a JSON Web Token
that Apple signs with one of its published keys. The server checks that signature against
Apple's public keys, that the token was made for this app (its bundle ID) and that it
hasn't expired, then reads the email from it. No Apple secret is needed or stored.

Someone who picks "Hide My Email" gets a relay address from Apple, which can't be on the
allow-list, so they are asked to sign in again and choose "Share My Email".
"""

import base64
from collections.abc import Callable

APPLE_ISSUER = "https://appleid.apple.com"
APPLE_KEYS_URL = "https://appleid.apple.com/auth/keys"
PRIVATE_RELAY = "@privaterelay.appleid.com"


def _b64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def pem_keys(jwks: dict) -> dict[str, str]:
    """Apple's key set {"keys": [{"kid", "kty", "n", "e"}, ...]} -> {kid: PEM public key}."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers

    keys = {}
    for key in jwks.get("keys", []):
        if key.get("kty") != "RSA" or not key.get("kid"):
            continue
        numbers = RSAPublicNumbers(
            int.from_bytes(_b64url(key["e"]), "big"), int.from_bytes(_b64url(key["n"]), "big")
        )
        pem = numbers.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        keys[key["kid"]] = pem.decode()
    return keys


def apple_keys() -> dict[str, str]:
    """Apple's current signing keys, fetched fresh so a key Apple rotates in just works."""
    import requests

    response = requests.get(APPLE_KEYS_URL, timeout=10)
    response.raise_for_status()
    return pem_keys(response.json())


def verify_apple(
    identity_token: str, bundle_id: str, keys: Callable[[], dict[str, str]] = apple_keys
) -> str | None:
    """The verified email in a Sign in with Apple token, or None.

    google-auth, which Google sign-in already uses, checks the signature, the audience
    (this app's bundle ID) and the expiry; this adds the issuer and the verified email."""
    from google.auth import exceptions, jwt

    try:
        claims = jwt.decode(identity_token, certs=keys(), audience=bundle_id)
    except (OSError, KeyError, ValueError, exceptions.GoogleAuthError):
        return None
    if claims.get("iss") != APPLE_ISSUER:
        return None
    if str(claims.get("email_verified", "")).lower() != "true":
        return None
    return claims.get("email", "").strip().lower() or None
