from pathlib import Path
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]

def test_templates_parse():
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")))
    for name in ("base.html", "teacher/dashboard.html", "student/dashboard.html", "admin/academic_management.html"):
        env.get_template(name)

def test_dashboard_templates_use_existing_endpoints():
    teacher = (ROOT / "templates/teacher/dashboard.html").read_text()
    student = (ROOT / "templates/student/dashboard.html").read_text()
    assert "url_for('teacher_qr')" in teacher
    assert "url_for('teacher_live_attendance')" in teacher
    assert "url_for('teacher_reports')" in teacher
    assert "url_for('teacher_import_students')" in teacher
    assert "url_for('student_scan')" in student
    assert "url_for('student_verify_otp')" in student
    assert "url_for('student_attendance')" in student
    assert "url_for('student_profile')" in student

def test_base_loads_ui_assets():
    base = (ROOT / "templates/base.html").read_text()
    assert "css/ui_enhancements.css" in base
    assert "js/ui_interactions.js" in base


def test_admin_academic_management_template_parses_and_uses_api_client():
    env = Environment(loader=FileSystemLoader(str(ROOT / "templates")))
    env.get_template("admin/academic_management.html")
    js = (ROOT / "static/js/admin_academic.js").read_text(encoding="utf-8")
    assert "X-CSRF-Token" in js
    for endpoint in ("students", "teachers", "classes", "subjects", "enrollments", "teacher-assignments"):
        assert endpoint in js
