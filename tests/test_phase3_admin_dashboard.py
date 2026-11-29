from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]


def test_admin_dashboard_uses_existing_database_aggregates():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    dashboard = source.split('def admin_dashboard():', 1)[1].split('@app.route("/admin/users"', 1)[0]
    for required in ["FROM users GROUP BY role", "FROM attendance_sessions", "FROM attendance_records",
                    "DATE_SUB(CURDATE(), INTERVAL 6 DAY)", "FROM subjects sub", "LIMIT 6"]:
        assert required in dashboard


def test_admin_dashboard_is_role_protected():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "admin_dashboard")
    decorators = [ast.unparse(item) for item in fn.decorator_list]
    assert "login_required('admin')" in decorators or 'login_required("admin")' in decorators


def test_admin_dashboard_template_contains_real_analytics_sections():
    template = (ROOT / "templates/admin/dashboard.html").read_text(encoding="utf-8")
    for section in ["Total users", "Attendance activity", "Attendance breakdown", "Subject performance",
                    "Verification health", "Recent attendance sessions"]:
        assert section in template
    assert "trend|tojson" in template and "status_counts|tojson" in template


def test_admin_charts_use_external_script_not_inline_javascript():
    template = (ROOT / "templates/admin/dashboard.html").read_text(encoding="utf-8")
    script = (ROOT / "static/js/admin_dashboard.js").read_text(encoding="utf-8")
    assert "static', filename='js/admin_dashboard.js'" in template
    assert "<script>" not in template
    assert "new window.Chart" in script
    assert "attendanceTrendChart" in script and "attendanceStatusChart" in script


def test_admin_dashboard_analytics_use_schema_supported_tables():
    schema = (ROOT / "database/schema.sql").read_text(encoding="utf-8")
    for table in ["CREATE TABLE users", "CREATE TABLE attendance_sessions", "CREATE TABLE attendance_records",
                  "CREATE TABLE subjects", "CREATE TABLE teachers", "CREATE TABLE class_sections"]:
        assert table in schema
