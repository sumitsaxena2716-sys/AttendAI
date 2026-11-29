"""Shared attendance-recording service for all attendance methods.

Callers own the transaction: commit on success and rollback on exceptions.
The database unique key (session_id, student_id) remains the final race-safe guard.
"""
from dataclasses import dataclass


ALLOWED_METHODS = {"qr", "face", "otp", "manual"}


class AttendanceError(Exception):
    """Expected attendance validation failure."""


@dataclass(frozen=True)
class AttendanceResult:
    attendance_id: int
    status: str
    method: str


def mark_attendance(
    cursor,
    *,
    session_id: int,
    student_id: int,
    method: str,
    status: str = "present",
    qr_verified: bool = False,
    face_verified: bool = False,
    face_confidence=None,
):
    """Validate session/enrollment/duplicate and insert one attendance row.

    The session row is locked with FOR UPDATE so concurrent attempts are
    serialized. The unique database constraint is still required.
    """
    if method not in ALLOWED_METHODS:
        raise AttendanceError("Unsupported attendance method.")
    if status not in {"present", "late"}:
        raise AttendanceError("Only present or late can be submitted by an attendance method.")

    cursor.execute(
        """SELECT session_id, subject_id, class_id, session_status,
                  (qr_expires_at <= NOW()) AS is_expired
           FROM attendance_sessions
           WHERE session_id=%s FOR UPDATE""",
        (session_id,),
    )
    attendance_session = cursor.fetchone()
    if not attendance_session:
        raise AttendanceError("Attendance session does not exist.")
    if attendance_session["session_status"] != "active":
        raise AttendanceError("Attendance session is not active.")
    if attendance_session["is_expired"]:
        raise AttendanceError("Attendance session has expired.")

    cursor.execute(
        """SELECT enrollment_id FROM enrollments
           WHERE student_id=%s AND subject_id=%s AND class_id=%s""",
        (student_id, attendance_session["subject_id"], attendance_session["class_id"]),
    )
    if not cursor.fetchone():
        raise AttendanceError("Student is not enrolled in this class.")

    cursor.execute(
        "SELECT attendance_id FROM attendance_records WHERE session_id=%s AND student_id=%s",
        (session_id, student_id),
    )
    if cursor.fetchone():
        raise AttendanceError("Attendance has already been recorded for this session.")

    cursor.execute(
        """INSERT INTO attendance_records
           (session_id, student_id, attendance_status, qr_verified, face_verified,
            face_confidence, attendance_method, verification_result)
           VALUES (%s,%s,%s,%s,%s,%s,%s,'genuine')""",
        (session_id, student_id, status, bool(qr_verified), bool(face_verified),
         face_confidence, method),
    )
    return AttendanceResult(cursor.lastrowid, status, method)
