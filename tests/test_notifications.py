from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf-8")
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")


def test_notification_api_routes_are_registered_and_authenticated():
    assert '@app.route("/api/notifications", methods=["GET"])' in APP
    assert '@app.route("/api/notifications/<int:notification_id>/read", methods=["POST"])' in APP
    assert '@app.route("/api/notifications/read-all", methods=["POST"])' in APP
    assert APP.count("@login_required()\ndef api_notification") >= 2


def test_notification_updates_are_scoped_to_current_user():
    assert "WHERE notification_id=%s AND user_id=%s" in APP
    assert "WHERE user_id=%s AND is_read=0" in APP


def test_notification_center_uses_existing_table_columns():
    assert "FROM notifications WHERE user_id=%s" in APP
    assert "notification_type,is_read,created_at" in APP
    assert "CREATE TABLE" not in APP


def test_common_layout_loads_notification_ui_for_authenticated_users():
    assert 'id="notificationBell"' in BASE
    assert 'id="notificationPanel"' in BASE
    assert "notifications.js" in BASE
    assert "csrf-token" in BASE


def test_notification_helper_uses_existing_schema_and_leaves_transaction_to_caller():
    assert 'def add_notification(cursor, user_id, title, message, notification_type="system")' in APP
    helper = APP.split("def add_notification(", 1)[1].split("\n\n@app.route", 1)[0]
    assert "INSERT INTO notifications" in helper
    assert "(user_id, title, message, notification_type, is_read)" in helper
    assert "VALUES (%s, %s, %s, %s, 0)" in helper
    assert "commit(" not in helper


def test_successful_qr_and_face_attendance_queue_student_notifications():
    assert '"Attendance marked: Present"' in APP
    assert "after QR and OTP verification" in APP
    assert "after Face and OTP verification" in APP
    assert APP.count("add_notification(") >= 3


def test_session_completion_notifies_absent_students_and_teacher_summary():
    assert "Attendance marked: Absent" in APP
    assert "ar.attendance_status='absent'" in APP
    assert "st.user_id IS NOT NULL" in APP
    assert '"Attendance session completed"' in APP
    assert "absent_count} student(s) were marked absent" in APP


def test_present_notifications_are_queued_after_attendance_insert_before_commit():
    qr_start = APP.index('if verification_method == "qr":\n            # QR scan + OTP is a complete valid factor pair.')
    qr_branch = APP[qr_start:].split(
        "# OTP is verified, but attendance is NOT marked", 1
    )[0]
    assert qr_branch.index("INSERT INTO attendance_records") < qr_branch.index("add_notification(") < qr_branch.index("db.commit()")

    face_branch = APP.split("def face_verify():", 1)[1].split(
        '@app.route("/teacher/dashboard")', 1
    )[0]
    assert face_branch.index("INSERT INTO attendance_records") < face_branch.index("add_notification(") < face_branch.index("db.commit()")


def test_absent_student_notifications_are_created_only_during_session_finalization():
    complete_branch = APP.split("def complete_session(session_id):", 1)[1].split(
        '@app.route("/admin/attendance/backfill")', 1
    )[0]
    assert "INSERT IGNORE INTO attendance_records" in complete_branch
    assert complete_branch.index("absent_count = max(cursor.rowcount, 0)") < complete_branch.index("INSERT INTO notifications") < complete_branch.index("db.commit()")
