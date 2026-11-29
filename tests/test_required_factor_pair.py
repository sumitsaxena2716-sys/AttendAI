from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app.py").read_text(encoding="utf-8")


def _function(name):
    tree = ast.parse(SOURCE)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(SOURCE, node)


def test_qr_verification_redirects_to_mandatory_otp():
    qr = _function("student_verify_qr")
    assert 'session["pending_qr_session_id"]' in qr
    assert 'student_verify_otp' in qr and 'verification_method' in qr
    assert "render_template(\"student/qr_verified.html\"" not in qr


def test_otp_qr_path_requires_prior_qr_scan_and_marks_qr_verified():
    otp = _function("student_verify_otp")
    assert 'if verification_method == "qr":' in otp
    assert 'session.get("pending_qr_session_id") != session_id' in otp
    assert "VALUES (%s, %s, 'present', TRUE, FALSE, NULL, 'genuine', 'qr')" in otp


def test_otp_face_path_does_not_mark_attendance_before_face():
    otp = _function("student_verify_otp")
    face_branch = otp.split('# OTP is verified, but attendance is NOT marked until Face succeeds.', 1)[1]
    assert 'session["pending_face_session_id"]' in face_branch
    assert 'session["pending_face_otp_id"]' in face_branch
    assert 'return redirect(url_for("face_verify"))' in face_branch
    assert "INSERT INTO attendance_records" not in face_branch


def test_face_route_requires_pending_verified_otp_and_marks_face_only():
    face = _function("face_verify")
    assert 'pending_face_session_id' in face
    assert 'pending_face_otp_id' in face
    assert 'JOIN attendance_otps o' in face
    assert 'if not matched:' in face
    assert "VALUES (%s, %s, 'present', FALSE, TRUE, %s, 'genuine', 'face')" in face


def test_face_route_supports_get_and_post():
    assert '@app.route("/student/face/verify", methods=["GET", "POST"])' in SOURCE


def test_otp_only_attendance_insert_is_removed():
    assert "'genuine', 'otp')" not in SOURCE
