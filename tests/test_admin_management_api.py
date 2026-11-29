"""Static regression checks for the admin core-management API.

Runtime/database endpoint tests belong to the full integration suite (ZIP 7).
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_admin_management_module_compiles():
    ast.parse((ROOT / "modules/admin_management.py").read_text(encoding="utf-8"))


def test_blueprint_exposes_expected_core_routes():
    source = (ROOT / "modules/admin_management.py").read_text(encoding="utf-8")
    for route in ["/students", "/teachers", "/classes", "/subjects", "/enrollments", "/teacher-assignments", "/csrf"]:
        assert route in source


def test_admin_management_api_has_role_guard():
    source = (ROOT / "modules/admin_management.py").read_text(encoding="utf-8")
    assert 'session.get("role") != "admin"' in source
    assert "@admin_api.before_request" in source


def test_admin_management_sql_is_parameterized():
    source = (ROOT / "modules/admin_management.py").read_text(encoding="utf-8")
    assert "VALUES(%s,%s,%s,'student')" in source
    assert "VALUES(%s,%s,%s,'teacher')" in source
    assert "WHERE student_id=%s" in source
    assert "WHERE teacher_id=%s" in source


def test_admin_management_does_not_hard_delete_core_records():
    source = (ROOT / "modules/admin_management.py").read_text(encoding="utf-8").upper()
    assert "DELETE FROM" not in source


def test_blueprint_registered_in_application():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "from modules.admin_management import admin_api" in source
    assert "app.register_blueprint(admin_api)" in source


def test_admin_academic_management_page_and_csrf_protection_are_wired():
    app_source = (ROOT / "app.py").read_text(encoding="utf-8")
    base_source = (ROOT.parent / "templates/base.html").read_text(encoding="utf-8") if (ROOT.parent / "templates/base.html").exists() else ""
    assert 'def admin_academic_management' in app_source
    assert '"POST", "PUT", "PATCH", "DELETE"' in app_source
