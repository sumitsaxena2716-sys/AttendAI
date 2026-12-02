import ast
from pathlib import Path
import pytest
from modules.ml import attendance_insight, required_attendance
from modules.face import FaceValidationError, encode_uploaded_face

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize("total,attended,expected", [
    (0,0,None),(10,0,0.0),(10,6,60.0),(10,7,70.0),(10,8,80.0),
    (4,4,100.0),(1,1,100.0),(100,74,74.0),(100,75,75.0),(100,76,76.0),
])
def test_attendance_percentage(total, attended, expected):
    assert attendance_insight(total, attended)["percentage"] == expected

@pytest.mark.parametrize("total,attended,level", [
    (0,0,"unknown"),(10,2,"high"),(10,6,"medium"),(10,8,"low"),(10,10,"low")
])
def test_risk_bands(total, attended, level):
    assert attendance_insight(total, attended)["risk_level"] == level

@pytest.mark.parametrize("total,attended,target,expected", [
    (10,5,75,10),(10,7,75,2),(10,8,75,0),(0,0,75,0),(4,1,75,8)
])
def test_required_attendance(total, attended, target, expected):
    assert required_attendance(total, attended, target) == expected

def test_required_attendance_rejects_bad_target():
    with pytest.raises(ValueError): required_attendance(10,5,100)

def test_attendance_insight_clamps_invalid_counts():
    assert attendance_insight(5,99)["percentage"] == 100.0
    assert attendance_insight(5,-2)["percentage"] == 0.0

def test_face_upload_requires_file():
    with pytest.raises(FaceValidationError): encode_uploaded_face(None)

class DummyUpload:
    filename = "bad.txt"
    mimetype = "text/plain"
    def read(self, size): return b"not an image"

def test_face_upload_rejects_unsupported_mime():
    with pytest.raises(FaceValidationError): encode_uploaded_face(DummyUpload())

def test_app_parses_as_python():
    ast.parse((ROOT/"app.py").read_text(encoding="utf-8"))

def test_no_hardcoded_development_secret():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "attendai-development-key" not in source

def test_debug_mode_disabled_in_entrypoint():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "app.run(host=Config.APP_HOST, port=Config.APP_PORT, debug=False)" in source

def test_logout_is_post_only():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    tree=ast.parse(source)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="logout")
    decorators=[ast.unparse(d) for d in fn.decorator_list]
    assert any("login_required" in d for d in decorators)
    assert any("POST" in d for d in decorators)

def test_csrf_guard_exists():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "def enforce_csrf" in source and "compare_digest" in source

def test_security_headers_exist():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    for header in ["X-Content-Type-Options","X-Frame-Options","Content-Security-Policy"]:
        assert header in source

def test_parameterized_queries_used_for_login():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "WHERE email=%s" in source

def test_duplicate_attendance_guard_exists():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "SELECT attendance_id FROM attendance_records WHERE session_id=%s AND student_id=%s" in source

def test_face_verification_required_before_insert():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "if not matched:" in source and "face_verified" in source

def test_environment_example_has_no_real_password():
    env=(ROOT/".env.example").read_text(encoding="utf-8")
    assert "replace-with-a-database-password" in env
    assert "Student@123" not in env

def test_venv_is_ignored():
    ignore=(ROOT/".gitignore").read_text(encoding="utf-8")
    assert "venv/" in ignore and ".env" in ignore

def test_required_pages_exist():
    for path in ["templates/errors/404.html","templates/admin/users.html","templates/teacher/reports.html","templates/student/face_register.html"]:
        assert (ROOT/path).is_file()

def test_forms_include_csrf_tokens():
    for path in ["templates/login.html","templates/teacher/qr.html","templates/admin/users.html","templates/student/face_register.html","templates/student/qr_verified.html"]:
        assert "csrf_token" in (ROOT/path).read_text(encoding="utf-8")

def test_teacher_subject_assignment_schema_exists():
    schema=(ROOT/"database/schema.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS teacher_subject_assignments" in schema

def test_teacher_qr_filters_assigned_classes():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "FROM teacher_subject_assignments tsa" in source
    assert "WHERE tsa.teacher_id=%s" in source

def test_qr_token_has_expiry():
    source = (ROOT / "app.py").read_text(encoding="utf-8")

    assert "secrets.token_urlsafe(32)" in source
    assert "INTERVAL 5 MINUTE" in source

def test_uploaded_face_size_limit():
    source=(ROOT/"modules/face/__init__.py").read_text(encoding="utf-8")
    assert "MAX_IMAGE_BYTES = 5 * 1024 * 1024" in source

def test_face_encoding_not_raw_image_storage():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "encrypt_embedding(encoding)" in source
    assert "face_image.save" not in source

def test_database_password_not_hardcoded():
    source = (ROOT / "config.py").read_text(encoding="utf-8")

    assert 'MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD"' in source
    assert 'os.getenv("DB_PASSWORD")' in source

def test_debug_disabled():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "debug=False" in source

def test_error_pages_exist():
    for code in ["400","403","404","500"]:
        assert (ROOT/f"templates/errors/{code}.html").exists()

def test_all_templates_parse():
    from jinja2 import Environment
    env=Environment()
    for template in (ROOT/"templates").rglob("*.html"):
        env.parse(template.read_text(encoding="utf-8"))

def test_logout_not_linked_as_get():
    for template in (ROOT/"templates").rglob("*.html"):
        assert "url_for('logout')" not in template.read_text(encoding="utf-8") or "method=\"post\"" in template.read_text(encoding="utf-8")


def test_face_embedding_is_encrypted_and_round_trips(monkeypatch):
    from cryptography.fernet import Fernet
    from modules.face import encrypt_embedding, _decrypt_embedding
    monkeypatch.setenv("FACE_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    vector=[0.125,0.25,0.5]
    encrypted=encrypt_embedding(vector)
    assert "0.125" not in encrypted
    assert _decrypt_embedding(encrypted)==vector


def test_face_encryption_fails_closed_without_key(monkeypatch):
    from modules.face import encrypt_embedding, FaceModuleUnavailable
    monkeypatch.delenv("FACE_ENCRYPTION_KEY", raising=False)
    with pytest.raises(FaceModuleUnavailable): encrypt_embedding([0.1]*128)

def test_template_route_references_resolve():
    import re
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    tree=ast.parse(source)
    route_functions={n.name for n in tree.body if isinstance(n,ast.FunctionDef)}
    references=set()
    for template in (ROOT/"templates").rglob("*.html"):
        references.update(re.findall(r"url_for\(['\"]([^'\"]+)", template.read_text(encoding="utf-8")))
    assert references - {"static"} <= route_functions

def test_teacher_report_scope_is_teacher_specific():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert "WHERE ats.teacher_id=%s" in source

def test_biometric_key_is_documented():
    assert "FACE_ENCRYPTION_KEY" in (ROOT/"README.md").read_text(encoding="utf-8")


def test_face_upload_rejects_spoofed_image_mime_before_native_decoder():
    class SpoofedImage:
        filename = "photo.png"
        mimetype = "image/png"
        def read(self, size): return b"this is not a png image"
    with pytest.raises(FaceValidationError):
        encode_uploaded_face(SpoofedImage())


def test_face_verification_rechecks_class_enrollment():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    face_flow=source.split('def face_verify():',1)[1].split('@app.route("/teacher/dashboard")',1)[0]
    assert "JOIN enrollments e" in face_flow
    assert "e.subject_id=ats.subject_id AND e.class_id=ats.class_id" in face_flow


def test_login_and_biometric_endpoints_have_rate_limits():
    source=(ROOT/"app.py").read_text(encoding="utf-8")
    assert 'sensitive_limiter.allow("login"' in source
    assert 'sensitive_limiter.allow("face-register"' in source
    assert 'sensitive_limiter.allow("face-verify"' in source


def test_fixed_window_limiter_blocks_and_resets():
    from modules.security import FixedWindowLimiter
    limiter=FixedWindowLimiter(limit=2, window_seconds=60)
    assert limiter.allow("login", "127.0.0.1", "a@example.com", now=100)
    assert limiter.allow("login", "127.0.0.1", "a@example.com", now=101)
    assert not limiter.allow("login", "127.0.0.1", "a@example.com", now=102)
    assert limiter.allow("login", "127.0.0.1", "a@example.com", now=161)
    limiter.reset("login", "127.0.0.1", "a@example.com")
    assert limiter.allow("login", "127.0.0.1", "a@example.com", now=162)


def test_fixed_window_limiter_separates_identity_and_scope():
    from modules.security import FixedWindowLimiter
    limiter=FixedWindowLimiter(limit=1, window_seconds=60)
    assert limiter.allow("login", "127.0.0.1", "a@example.com", now=1)
    assert not limiter.allow("login", "127.0.0.1", "a@example.com", now=2)
    assert limiter.allow("login", "127.0.0.1", "b@example.com", now=2)
    assert limiter.allow("face-verify", "127.0.0.1", "a@example.com", now=2)


def test_excel_parser_rejects_non_zip_payload_named_xlsx():
    from modules.roster_import import read_excel_rows
    class BadWorkbook:
        filename="roster.xlsx"
        def read(self, size): return b"not a zip archive"
    with pytest.raises(ValueError, match="corrupted or invalid"):
        read_excel_rows(BadWorkbook())


def test_excel_parser_rejects_high_compression_ratio():
    import io, zipfile
    from modules.roster_import import read_excel_rows
    payload=io.BytesIO()
    with zipfile.ZipFile(payload,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", "A" * 50000)
    class BombWorkbook:
        filename="roster.xlsx"
        def read(self, size): return payload.getvalue()
    with pytest.raises(ValueError, match="compression ratio"):
        read_excel_rows(BombWorkbook())


def test_face_upload_rejects_excessive_pixel_dimensions():
    from PIL import Image
    import io
    output=io.BytesIO()
    Image.new("RGB",(5000,5000)).save(output,format="PNG")
    class OversizedImage:
        filename="large.png"
        mimetype="image/png"
        def read(self,size): return output.getvalue()
    with pytest.raises(FaceValidationError, match="dimensions"):
        encode_uploaded_face(OversizedImage())
