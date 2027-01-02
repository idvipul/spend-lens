"""Sign in with Apple: the token check, with a key made here standing in for Apple's."""

import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from spendlens.api.apple import APPLE_ISSUER, pem_keys, verify_apple

BUNDLE = "com.example.spendlens"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@pytest.fixture(scope="module")
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def jwks(key):
    numbers = key.public_key().public_numbers()
    as_bytes = lambda n: n.to_bytes((n.bit_length() + 7) // 8, "big")  # noqa: E731
    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": "k1",
                "alg": "RS256",
                "use": "sig",
                "n": b64(as_bytes(numbers.n)),
                "e": b64(as_bytes(numbers.e)),
            }
        ]
    }


def token(key, **changes):
    now = int(time.time())
    claims = {
        "iss": APPLE_ISSUER,
        "aud": BUNDLE,
        "sub": "001.abc",
        "iat": now,
        "exp": now + 600,
        "email": "Me@Gmail.com",
        "email_verified": "true",
    }
    claims.update(changes)
    header = {"alg": "RS256", "kid": "k1"}
    body = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(claims).encode())}"
    signature = key.sign(body.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{body}.{b64(signature)}"


@pytest.fixture
def keys(jwks):
    return lambda: pem_keys(jwks)


def test_a_token_apple_signed_for_this_app_gives_its_email(key, keys):
    assert verify_apple(token(key), BUNDLE, keys) == "me@gmail.com"


def test_a_token_for_another_app_is_turned_away(key, keys):
    assert verify_apple(token(key, aud="com.other.app"), BUNDLE, keys) is None


def test_an_expired_token_is_turned_away(key, keys):
    old = int(time.time()) - 3600
    assert verify_apple(token(key, iat=old - 600, exp=old), BUNDLE, keys) is None


def test_a_token_not_from_apple_is_turned_away(key, keys):
    assert verify_apple(token(key, iss="https://example.com"), BUNDLE, keys) is None


def test_an_unverified_email_is_turned_away(key, keys):
    assert verify_apple(token(key, email_verified="false"), BUNDLE, keys) is None


def test_a_token_signed_with_another_key_is_turned_away(keys):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert verify_apple(token(other), BUNDLE, keys) is None


def test_a_broken_token_or_unreachable_keys_give_none(key, keys):
    assert verify_apple("not-a-token", BUNDLE, keys) is None

    def offline():
        raise OSError("no network")

    assert verify_apple(token(key), BUNDLE, offline) is None
