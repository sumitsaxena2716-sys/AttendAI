from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]


def _function_source(name):
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(source, node)


def test_current_year_is_supplied_globally_by_context_processor():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '"current_year": datetime.now().year' in source
    assert "{{ current_year }}" in (ROOT / "templates/admin/dashboard.html").read_text(encoding="utf-8")
    assert "{{ current_year }}" in (ROOT / "templates/base.html").read_text(encoding="utf-8")


def test_admin_dashboard_displays_all_three_user_roles():
    template = (ROOT / "templates/admin/dashboard.html").read_text(encoding="utf-8")
    assert "counts.get('student',0)" in template
    assert "counts.get('teacher',0)" in template
    assert "counts.get('admin',0)" in template
    route = _function_source("admin_dashboard")
    assert 'for role_name in ("student", "teacher", "admin")' in route


def test_admin_and_teacher_active_session_metrics_exclude_expired_qr():
    admin = _function_source("admin_dashboard")
    teacher = _function_source("teacher_dashboard")
    assert "session_status='active' AND qr_expires_at>NOW()" in admin
    assert "session_status='active' AND qr_expires_at>NOW()" in teacher


def test_recent_session_lists_display_expired_active_qr_as_expired():
    admin = _function_source("admin_dashboard")
    teacher = _function_source("teacher_live_attendance")
    assert "qr_expires_at<=NOW() THEN 'expired'" in admin
    assert "qr_expires_at<=NOW() THEN 'expired'" in teacher


def test_qr_and_face_verification_use_database_clock_for_expiry():
    qr = _function_source("student_verify_qr")
    face = _function_source("face_verify")
    assert "ats.qr_expires_at <= NOW()" in qr
    assert "row[\"is_expired\"]" in qr
    assert "ats.qr_expires_at <= NOW()" in face
    assert "data[\"is_expired\"]" in face
    assert "datetime.now() > row[\"qr_expires_at\"]" not in qr
    assert "datetime.now() > data[\"qr_expires_at\"]" not in face


def test_admin_trend_uses_database_date_as_its_calendar_anchor():
    route = _function_source("admin_dashboard")
    assert "SELECT CURDATE() AS database_today" in route
    assert "database_today - timedelta(days=offset)" in route


def test_face_dependency_error_points_to_real_requirements_file():
    source = (ROOT / "modules/face/__init__.py").read_text(encoding="utf-8")
    assert "pip install -r requirements.txt" in source
    assert "requirements-face.txt" not in source


def test_readme_matches_actual_teacher_assignment_schema():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    schema = (ROOT / "database/schema.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS teacher_subject_assignments" in schema
    assert "Teacher subject/class assignments are supported" in readme
    assert "No per-teacher subject assignment table exists" not in readme


def test_student_face_registration_navigation_uses_real_endpoint_name():
    template = (ROOT / "templates/base.html").read_text(encoding="utf-8")
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "['student_profile','face_register']" in template
    assert "student_face_register" not in template
    assert "def face_register():" in source


def test_every_post_form_includes_csrf_token():
    import re
    for path in (ROOT / "templates").rglob("*.html"):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"<form\b[^>]*>(.*?)</form>", source, re.I | re.S):
            opening = source[match.start():source.find(">", match.start()) + 1]
            if re.search(r"method\s*=\s*['\"]post['\"]", opening, re.I):
                assert "csrf_token" in match.group(1), f"Missing CSRF token in {path}"


def test_templates_do_not_contain_inline_executable_scripts():
    import re
    for path in (ROOT / "templates").rglob("*.html"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>", source, re.I), str(path)


def test_complete_session_uses_dictionary_cursor_for_teacher_lookup():
    route = _function_source("complete_session")
    assert "db.cursor(dictionary=True)" in route
    assert "teacher_id_for(session[\"user_id\"], cursor)" in route


def test_completed_session_finalizes_unmarked_enrolled_students_as_absent():
    route = _function_source("complete_session")
    assert "INSERT IGNORE INTO attendance_records" in route
    assert "JOIN enrollments e ON e.subject_id=ats.subject_id AND e.class_id=ats.class_id" in route
    assert "'absent', FALSE, FALSE" in route
    assert "LEFT JOIN attendance_records ar" in route
    assert "ar.attendance_id IS NULL" in route
    assert "session_status IN ('active','expired')" in route


def test_expired_teacher_sessions_can_still_be_finalized():
    template = (ROOT / "templates/teacher/live_attendance.html").read_text(encoding="utf-8")
    assert "item.session_status in ['active', 'expired']" in template
    assert "Finalize session" in template


def test_qr_session_creation_uses_database_clock_for_start_and_expiry():
    route = _function_source("teacher_qr")
    assert "CURDATE(),CURTIME(),%s,DATE_ADD(NOW(), INTERVAL 5 MINUTE)" in route
    assert "now = datetime.now()" not in route


def test_user_provisioning_script_contains_no_bundled_demo_credentials():
    source = (ROOT / "database/create_test_users.py").read_text(encoding="utf-8")
    for forbidden in ["Student@123", "Teacher@123", "Admin@123", "student@attendai.com", "teacher@attendai.com", "admin@attendai.com"]:
        assert forbidden not in source
    assert "getpass(" in source
    assert "generate_password_hash(password)" in source
    assert "MYSQL_PASSWORD=\"" not in source


def test_secret_key_is_required_even_in_testing_and_no_fallback_exists():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '"SECRET_KEY"' in source
    assert "len(_secret_key.strip()) < 32" in source
    assert "if not app.config.get(\"TESTING\")" not in source
    assert "test-only-secret-key" not in source
    assert 'raise RuntimeError(' in source


def test_env_example_does_not_supply_a_usable_secret_key():
    source = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "SECRET_KEY=replace-with-a-long-random-secret" in source
    assert "SECRET_KEY=test" not in source


def test_historical_backfill_is_admin_only_and_uses_explicit_roster_selection():
    listing = _function_source("admin_attendance_backfill")
    detail = _function_source("admin_attendance_backfill_session")
    app_source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '@app.route("/admin/attendance/backfill")\n@login_required("admin")' in app_source
    assert '@app.route("/admin/attendance/backfill/<int:session_id>", methods=["GET", "POST"])\n@login_required("admin")' in app_source
    assert "WHERE ats.session_status='completed'" in listing
    assert "SELECT COUNT(*) FROM students" in listing
    assert 'request.form.getlist("student_ids")' in detail
    assert "SELECT student_id FROM students WHERE student_id IN" in detail
    assert 'request.form.get("confirmation", "").strip() != "BACKFILL"' in detail
    assert 'request.form.get("roster_confirmed") != "on"' in detail
    assert "FOR UPDATE" in detail
    assert "INSERT IGNORE INTO attendance_records" in detail
    assert "db.commit()" in detail and "db.rollback()" in detail
    assert 'locked_session["session_status"] != "completed"' in detail
    assert "JOIN enrollments e ON e.student_id=s.student_id" not in detail


def test_historical_backfill_ui_requires_manual_selection_and_has_csrf():
    preview = (ROOT / "templates/admin/attendance_backfill_preview.html").read_text(encoding="utf-8")
    listing = (ROOT / "templates/admin/attendance_backfill.html").read_text(encoding="utf-8")
    assert "Select only students confirmed by your historical register" in preview
    assert 'name="student_ids"' in preview
    assert 'name="csrf_token"' in preview
    assert 'name="roster_confirmed"' in preview
    assert 'name="confirmation"' in preview
    assert "current enrollment list may differ" in listing
    assert 'admin_backfill.js' in preview


def test_historical_backfill_navigation_is_admin_only():
    template = (ROOT / "templates/base.html").read_text(encoding="utf-8")
    assert "admin_attendance_backfill" in template
    assert "{% if role == 'admin' %}" in template


def test_teacher_import_can_attach_existing_unlinked_teacher_login():
    route = _function_source("admin_import_teachers")
    assert 'SELECT user_id,username,role FROM users WHERE email=%s' in route
    assert 'existing["role"] != "teacher"' in route
    assert 'SELECT teacher_id FROM teachers WHERE user_id=%s' in route
    assert 'INSERT INTO teachers(user_id,employee_id,full_name,department)' in route


def test_teacher_dashboard_route_is_registered_and_requires_teacher_role():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert '@app.route("/teacher/dashboard")\n@login_required("teacher")\ndef teacher_dashboard()' in source
