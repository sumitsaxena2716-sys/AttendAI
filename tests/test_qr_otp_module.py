import re
import pytest

from modules.otp_attendance import generate_otp, hash_otp, verify_otp, OTP_TTL_SECONDS, OTP_MAX_ATTEMPTS
from modules.attendance_engine import ALLOWED_METHODS, AttendanceError, mark_attendance


def test_generated_otp_is_six_digits():
    assert re.fullmatch(r"[0-9]{6}", generate_otp())


def test_otp_hash_verifies_and_is_not_plaintext():
    code = "004219"
    hashed = hash_otp(code)
    assert hashed != code
    assert verify_otp(code, hashed)
    assert not verify_otp("004218", hashed)


def test_otp_policy():
    assert OTP_TTL_SECONDS == 120
    assert OTP_MAX_ATTEMPTS == 5


def test_otp_rejects_malformed_code():
    with pytest.raises(ValueError):
        hash_otp("123")


def test_attendance_method_allowlist():
    assert ALLOWED_METHODS == {"qr", "face", "otp", "manual"}


@pytest.mark.parametrize("method", ["unknown", "QR", "admin"])
def test_attendance_engine_rejects_unknown_method_before_database(method):
    class NeverCalledCursor:
        def execute(self, *args, **kwargs):
            raise AssertionError("database must not be touched for invalid method")
    with pytest.raises(AttendanceError):
        mark_attendance(NeverCalledCursor(), session_id=1, student_id=1, method=method)


def test_otp_attempts_are_scoped_to_each_student():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert "attendance_otp_attempts" in source
    assert "WHERE otp_id=%s AND student_id=%s FOR UPDATE" in source
    assert "UPDATE attendance_otps SET consumed_at" not in source
