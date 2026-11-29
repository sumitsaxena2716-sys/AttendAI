"""Session-bound, short-lived, single-use teacher-authorized OTP helpers."""
import hashlib
import hmac
import secrets


OTP_TTL_SECONDS = 120
OTP_MAX_ATTEMPTS = 5
_HASH_NAME = "sha256"
_ITERATIONS = 310_000


def generate_otp():
    """Return a cryptographically secure six-digit OTP, including leading zeroes."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp: str) -> str:
    """Hash an OTP with PBKDF2-HMAC-SHA256 and a unique random salt."""
    if not isinstance(otp, str) or len(otp) != 6 or not otp.isdigit():
        raise ValueError("OTP must contain exactly six digits.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(_HASH_NAME, otp.encode("ascii"), salt, _ITERATIONS)
    return f"pbkdf2_sha256${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_otp(otp: str, otp_hash: str) -> bool:
    if not isinstance(otp, str) or len(otp) != 6 or not otp.isdigit():
        return False
    try:
        algorithm, iterations, salt_hex, digest_hex = otp_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations)
        if iterations < 100_000 or iterations > 1_000_000:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(_HASH_NAME, otp.encode("ascii"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (AttributeError, TypeError, ValueError):
        return False
