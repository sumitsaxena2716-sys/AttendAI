import base64
import csv
import io
import json
import logging
import secrets
import re
from datetime import datetime, timedelta
from functools import wraps

import qrcode
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
    send_file,
)
from werkzeug.security import check_password_hash, generate_password_hash
from modules.roster_import import (
    read_excel_rows,
    validate_teacher_rows,
    validate_student_rows,
)

from config import Config
from modules.database import get_db_connection
from modules.face import (
    FaceModuleUnavailable,
    FaceValidationError,
    compare_face,
    encode_uploaded_face,
    encrypt_embedding,
)
from modules.ml import attendance_insight, required_attendance
from modules.admin_management import admin_api
from modules.security import sensitive_limiter, write_audit_log

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("attendai")

app = Flask(__name__)
app.config.from_object(Config)

# Register Admin Management API
app.register_blueprint(admin_api)


# Never use a built-in signing key, including in tests. Tests/deployments must
# provide their own key explicitly so a mis-set TESTING flag cannot weaken sessions.
_secret_key = app.config.get("SECRET_KEY")
if not isinstance(_secret_key, str) or len(_secret_key.strip()) < 32:
    raise RuntimeError(
        "A strong SECRET_KEY is required (minimum 32 characters). "
        "Set it in the environment or .env file; generate one with "
        'python -c "import secrets; print(secrets.token_urlsafe(48))".'
    )
app.config["SECRET_KEY"] = _secret_key.strip()


def db_or_error():
    db = get_db_connection()
    if db is None:
        raise RuntimeError(
            "Database is unavailable. Check the database service and environment configuration."
        )
    return db


def csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


@app.context_processor
def inject_security_context():
    return {"csrf_token": csrf_token, "current_year": datetime.now().year}


@app.before_request
def enforce_csrf():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("_csrf_token")
        supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if (
            not expected
            or not supplied
            or not secrets.compare_digest(expected, supplied)
        ):
            abort(
                400,
                description="Invalid or missing security token. Refresh the page and try again.",
            )


@app.before_request
def enforce_temporary_password_change():
    if not session.get("user_id") or not session.get("must_change_password"):
        return None
    allowed_endpoints = {"account_change_password", "logout", "static"}
    if request.endpoint in allowed_endpoints:
        return None
    return redirect(url_for("account_change_password"))


@app.after_request
def security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=()")
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com 'unsafe-inline'; font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net; script-src 'self' https://cdn.jsdelivr.net https://unpkg.com; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if request.path != "/login":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def login_required(role=None):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("login", next=request.path))
            if role and session.get("role") != role:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def student_id_for(user_id, cursor):
    cursor.execute("SELECT student_id FROM students WHERE user_id=%s", (user_id,))
    row = cursor.fetchone()
    return row["student_id"] if row else None


def teacher_id_for(user_id, cursor):
    cursor.execute("SELECT teacher_id FROM teachers WHERE user_id=%s", (user_id,))
    row = cursor.fetchone()
    return row["teacher_id"] if row else None


def close_db(cursor=None, db=None):
    if cursor:
        cursor.close()
    if db:
        db.close()


def add_notification(cursor, user_id, title, message, notification_type="system"):
    """Queue a notification inside the caller's transaction; caller owns commit/rollback."""
    if not user_id:
        return
    cursor.execute(
        """INSERT INTO notifications
           (user_id, title, message, notification_type, is_read)
           VALUES (%s, %s, %s, %s, 0)""",
        (user_id, title[:150], message, notification_type),
    )


@app.route("/notifications")
@login_required()
def notification_center():
    return render_template("notifications.html")


@app.route("/api/notifications", methods=["GET"])
@login_required()
def api_notifications():
    """Return only the signed-in user's recent notifications and unread count."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        user_id = session["user_id"]
        cursor.execute(
            "SELECT notification_id,title,message,notification_type,is_read,created_at "
            "FROM notifications WHERE user_id=%s ORDER BY created_at DESC, notification_id DESC LIMIT 30",
            (user_id,),
        )
        rows = cursor.fetchall()
        cursor.execute(
            "SELECT COUNT(*) AS unread_count FROM notifications WHERE user_id=%s AND is_read=0",
            (user_id,),
        )
        unread = cursor.fetchone() or {"unread_count": 0}
        for row in rows:
            created = row.get("created_at")
            row["created_at"] = created.isoformat() if created else None
            row["is_read"] = bool(row.get("is_read"))
        return jsonify(notifications=rows, unread_count=int(unread.get("unread_count") or 0))
    except RuntimeError:
        return jsonify(error="Notifications are temporarily unavailable."), 503
    except Exception:
        logger.exception("Notification list failed for user_id=%s", session.get("user_id"))
        return jsonify(error="Unable to load notifications."), 500
    finally:
        close_db(cursor, db)


@app.route("/api/notifications/<int:notification_id>/read", methods=["POST"])
@login_required()
def api_notification_mark_read(notification_id):
    """Mark one notification read, scoped to its owner to prevent IDOR."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor()
        cursor.execute(
            "UPDATE notifications SET is_read=1 WHERE notification_id=%s AND user_id=%s",
            (notification_id, session["user_id"]),
        )
        db.commit()
        if cursor.rowcount == 0:
            return jsonify(error="Notification not found."), 404
        return jsonify(success=True)
    except RuntimeError:
        return jsonify(error="Notifications are temporarily unavailable."), 503
    except Exception:
        if db:
            db.rollback()
        logger.exception("Mark notification read failed for user_id=%s", session.get("user_id"))
        return jsonify(error="Unable to update notification."), 500
    finally:
        close_db(cursor, db)


@app.route("/api/notifications/read-all", methods=["POST"])
@login_required()
def api_notifications_mark_all_read():
    """Mark all notifications read for the signed-in user only."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor()
        cursor.execute(
            "UPDATE notifications SET is_read=1 WHERE user_id=%s AND is_read=0",
            (session["user_id"],),
        )
        db.commit()
        return jsonify(success=True, updated=cursor.rowcount)
    except RuntimeError:
        return jsonify(error="Notifications are temporarily unavailable."), 503
    except Exception:
        if db:
            db.rollback()
        logger.exception("Mark all notifications read failed for user_id=%s", session.get("user_id"))
        return jsonify(error="Unable to update notifications."), 500
    finally:
        close_db(cursor, db)


@app.route("/")
def home():
    if session.get("role") == "student":
        return redirect(url_for("student_dashboard"))
    if session.get("role") == "teacher":
        return redirect(url_for("teacher_dashboard"))
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("login"))


@app.route("/health")
def health():
    # Liveness only; does not expose database credentials or infrastructure details.
    return jsonify(status="ok"), 200


@app.route("/db-test")
@login_required("admin")
def db_test():
    db = None
    try:
        db = db_or_error()
        return jsonify(status="ok", database="connected")
    except RuntimeError:
        return jsonify(status="error", message="Database unavailable"), 503
    finally:
        close_db(db=db)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not email or len(email) > 100 or not password or len(password) > 1024:
            flash("Enter a valid email and password.", "danger")
            return redirect(url_for("login"))
        if not sensitive_limiter.allow("login", request.remote_addr, email):
            flash(
                "Too many login attempts. Wait 15 minutes before trying again.",
                "danger",
            )
            return redirect(url_for("login")), 429
        db = cursor = None
        try:
            db = db_or_error()
            cursor = db.cursor(dictionary=True)
            cursor.execute(
                "SELECT user_id,email,password_hash,role,is_active,must_change_password FROM users WHERE email=%s LIMIT 1",
                (email,),
            )
            user = cursor.fetchone()
            if (
                not user
                or not user["is_active"]
                or not check_password_hash(user["password_hash"], password)
            ):
                flash("Invalid email or password.", "danger")
                return redirect(url_for("login"))
            sensitive_limiter.reset("login", request.remote_addr, email)
            session.clear()
            session.permanent = True
            session["user_id"] = user["user_id"]
            session["email"] = user["email"]
            session["role"] = user["role"]
            session["must_change_password"] = bool(user.get("must_change_password", False))
            session["_csrf_token"] = secrets.token_urlsafe(32)
            if session["must_change_password"]:
                return redirect(url_for("account_change_password"))
            return redirect(
                {
                    "student": url_for("student_dashboard"),
                    "teacher": url_for("teacher_dashboard"),
                    "admin": url_for("admin_dashboard"),
                }.get(user["role"], url_for("login"))
            )
        except RuntimeError:
            flash("The service is temporarily unavailable. Please try again.", "danger")
            return redirect(url_for("login"))
        finally:
            close_db(cursor, db)
    return render_template("login.html")


@app.route("/account/change-password", methods=["GET", "POST"])
@login_required()
def account_change_password():
    if request.method == "GET":
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password")))

    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not current_password or not new_password or not confirm_password:
        flash("Please complete all password fields.", "danger")
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 400
    if len(new_password) < 10 or len(new_password) > 1024:
        flash("New password must be at least 10 characters long.", "danger")
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 400
    if new_password != confirm_password:
        flash("New password and confirmation do not match.", "danger")
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 400
    if secrets.compare_digest(current_password, new_password):
        flash("New password must be different from your current password.", "danger")
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 400

    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        cursor.execute("SELECT password_hash FROM users WHERE user_id=%s AND is_active=TRUE LIMIT 1", (session["user_id"],))
        user = cursor.fetchone()
        if not user or not check_password_hash(user["password_hash"], current_password):
            flash("Current password is incorrect.", "danger")
            return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 400
        cursor.execute(
            "UPDATE users SET password_hash=%s, must_change_password=FALSE WHERE user_id=%s",
            (generate_password_hash(new_password), session["user_id"]),
        )
        db.commit()
        session["must_change_password"] = False
        session["_csrf_token"] = secrets.token_urlsafe(32)
        flash("Your password has been changed successfully.", "success")
        return redirect(url_for("home"))
    except RuntimeError:
        flash("Password service is temporarily unavailable. Please try again.", "danger")
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 503
    except Exception:
        if db:
            db.rollback()
        logger.exception("Password change failed for user_id=%s", session.get("user_id"))
        flash("Unable to change password right now. Please try again.", "danger")
        return render_template("account/change_password.html", forced=bool(session.get("must_change_password"))), 500
    finally:
        close_db(cursor, db)


@app.route("/logout", methods=["POST"])
@login_required()
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/student/dashboard")
@login_required("student")
def student_dashboard():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        cursor.execute(
            "SELECT student_id,roll_number,full_name,course,semester,section FROM students WHERE user_id=%s",
            (session["user_id"],),
        )
        student = cursor.fetchone()
        if not student:
            abort(404)
        sid = student["student_id"]
        cursor.execute(
            """SELECT COUNT(*) total_classes, COALESCE(SUM(attendance_status IN ('present','late')),0) present_count,
                          COALESCE(SUM(attendance_status='absent'),0) absent_count FROM attendance_records WHERE student_id=%s""",
            (sid,),
        )
        stats = cursor.fetchone()
        total = stats["total_classes"] or 0
        present = stats["present_count"] or 0
        insight = attendance_insight(total, present)
        cursor.execute(
            "SELECT prediction_value FROM ml_predictions WHERE student_id=%s AND prediction_type='risk_score' ORDER BY generated_at DESC LIMIT 1",
            (sid,),
        )
        risk = cursor.fetchone()
        cursor.execute(
            "SELECT title,message,created_at FROM notifications WHERE user_id=%s ORDER BY created_at DESC LIMIT 5",
            (session["user_id"],),
        )
        notices = cursor.fetchall()
        return render_template(
            "student/dashboard.html",
            student=student,
            attendance_percentage=insight["percentage"],
            present_count=present,
            absent_count=stats["absent_count"] or 0,
            risk_score=risk["prediction_value"] if risk else insight["risk_level"],
            ai_insights=[insight["message"]],
            notifications=notices,
        )
    except RuntimeError:
        flash("Database unavailable. Please try again.", "danger")
        return redirect(url_for("login"))
    finally:
        close_db(cursor, db)


@app.route("/student/attendance")
@login_required("student")
def student_attendance():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        sid = student_id_for(session["user_id"], cursor)
        if not sid:
            abort(404)
        cursor.execute(
            """SELECT COUNT(*) total_classes, COALESCE(SUM(attendance_status IN ('present','late')),0) present_count,
                          COALESCE(SUM(attendance_status='absent'),0) absent_count FROM attendance_records WHERE student_id=%s""",
            (sid,),
        )
        stats = cursor.fetchone()
        total = stats["total_classes"] or 0
        present = stats["present_count"] or 0
        pct = round(present * 100 / total, 2) if total else None
        cursor.execute(
            """SELECT sub.subject_code,sub.subject_name,COUNT(ar.attendance_id) total_classes,
          COALESCE(SUM(ar.attendance_status IN ('present','late')),0) present_count,
          COALESCE(SUM(ar.attendance_status='absent'),0) absent_count
          FROM attendance_records ar JOIN attendance_sessions ats ON ar.session_id=ats.session_id
          JOIN subjects sub ON ats.subject_id=sub.subject_id WHERE ar.student_id=%s
          GROUP BY sub.subject_id,sub.subject_code,sub.subject_name ORDER BY sub.subject_name""",
            (sid,),
        )
        subjects = cursor.fetchall()
        for item in subjects:
            item["attendance_percentage"] = (
                round(item["present_count"] * 100 / item["total_classes"], 2)
                if item["total_classes"]
                else 0
            )
        cursor.execute(
            """SELECT ats.session_date,sub.subject_name,ar.attendance_status,ar.verification_result,ar.marked_at
          FROM attendance_records ar JOIN attendance_sessions ats ON ar.session_id=ats.session_id
          JOIN subjects sub ON ats.subject_id=sub.subject_id WHERE ar.student_id=%s ORDER BY ar.marked_at DESC LIMIT 20""",
            (sid,),
        )
        recent = cursor.fetchall()
        return render_template(
            "student/attendance.html",
            attendance_percentage=pct,
            present_count=present,
            absent_count=stats["absent_count"] or 0,
            subject_attendance=subjects,
            recent_attendance=recent,
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("student_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/student/profile")
@login_required("student")
def student_profile():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        cursor.execute(
            """SELECT s.student_id,s.roll_number,s.full_name,s.course,s.semester,s.section,u.email
          FROM students s JOIN users u ON s.user_id=u.user_id WHERE s.user_id=%s""",
            (session["user_id"],),
        )
        student = cursor.fetchone()
        if not student:
            abort(404)
        cursor.execute(
            "SELECT is_verified,registered_at,updated_at FROM face_profiles WHERE student_id=%s",
            (student["student_id"],),
        )
        face = cursor.fetchone()
        return render_template(
            "student/profile.html", student=student, face_profile=face
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("student_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/student/face/register", methods=["GET", "POST"])
@login_required("student")
def face_register():
    if request.method == "GET":
        return render_template("student/face_register.html")
    if not sensitive_limiter.allow("face-register", request.remote_addr, str(session.get("user_id"))):
        flash(
            "Too many biometric registration attempts. Try again in 15 minutes.",
            "danger",
        )
        return redirect(url_for("student_profile")), 429
    db = cursor = None
    try:
        encoding, _ = encode_uploaded_face(request.files.get("face_image"))
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        sid = student_id_for(session["user_id"], cursor)
        if not sid:
            abort(404)
        cursor.execute(
            """INSERT INTO face_profiles(student_id,face_embedding,image_quality_score,is_verified)
          VALUES(%s,%s,%s,TRUE) ON DUPLICATE KEY UPDATE face_embedding=VALUES(face_embedding),
          image_quality_score=VALUES(image_quality_score),is_verified=TRUE,updated_at=CURRENT_TIMESTAMP""",
            (sid, encrypt_embedding(encoding), None),
        )
        db.commit()
        flash("Face profile registered successfully.", "success")
        if session.get("pending_face_session_id") and session.get("pending_face_otp_id"):
            return redirect(url_for("face_verify"))
        return redirect(url_for("student_profile"))
    except FaceModuleUnavailable as exc:
        flash(str(exc), "danger")
        return redirect(url_for("face_register"))
    except FaceValidationError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("face_register"))
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable. Face profile was not saved.", "danger")
        return redirect(url_for("face_register"))
    finally:
        close_db(cursor, db)


@app.route("/student/scan")
@login_required("student")
def student_scan():
    token = request.args.get("token", "").strip()
    if token and len(token) > 255:
        token = ""
    return render_template("student/scan_qr.html", qr_token=token or None)


@app.route("/student/verify-qr", methods=["POST"])
@login_required("student")
def student_verify_qr():
    token = request.form.get("qr_token", "").strip()
    if not token or len(token) > 255:
        flash("Invalid QR code.", "danger")
        return redirect(url_for("student_scan"))
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        sid = student_id_for(session["user_id"], cursor)
        if not sid:
            abort(404)
        cursor.execute(
            """SELECT ats.session_id,ats.subject_id,ats.class_id,ats.qr_expires_at,ats.session_status,
          (ats.qr_expires_at <= NOW()) AS is_expired,
          sub.subject_code,sub.subject_name,c.class_name,c.semester,c.section
          FROM attendance_sessions ats JOIN subjects sub ON ats.subject_id=sub.subject_id
          JOIN class_sections c ON ats.class_id=c.class_id WHERE ats.qr_token=%s LIMIT 1""",
            (token,),
        )
        row = cursor.fetchone()
        if not row or row["session_status"] != "active":
            flash("Invalid or inactive QR session.", "danger")
            return redirect(url_for("student_scan"))
        if row["is_expired"]:
            cursor.execute(
                "UPDATE attendance_sessions SET session_status='expired' WHERE session_id=%s",
                (row["session_id"],),
            )
            db.commit()
            flash("This QR code has expired. Ask the teacher for a new one.", "danger")
            return redirect(url_for("student_scan"))
        cursor.execute(
            "SELECT enrollment_id FROM enrollments WHERE student_id=%s AND subject_id=%s AND class_id=%s",
            (sid, row["subject_id"], row["class_id"]),
        )
        if not cursor.fetchone():
            flash("You are not enrolled in this class.", "danger")
            return redirect(url_for("student_scan"))
        cursor.execute(
            "SELECT attendance_id FROM attendance_records WHERE session_id=%s AND student_id=%s",
            (row["session_id"], sid),
        )
        if cursor.fetchone():
            flash("Attendance has already been recorded for this session.", "warning")
            return redirect(url_for("student_attendance"))
        # QR is one allowed factor; OTP remains mandatory before attendance is recorded.
        session["pending_qr_session_id"] = int(row["session_id"])
        session.pop("pending_face_session_id", None)
        session.pop("pending_face_otp_id", None)
        return redirect(url_for(
            "student_verify_otp",
            session_id=row["session_id"],
            verification_method="qr",
        ))
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("student_scan"))
    finally:
        close_db(cursor, db)



@app.route("/student/verify-otp", methods=["GET", "POST"])
@login_required("student")
def student_verify_otp():
    db = cursor = None

    if request.method == "POST":
        if not sensitive_limiter.allow(
            "otp-verify",
            request.remote_addr,
            str(session.get("user_id"))
        ):
            flash("Too many verification requests. Please try again later.", "danger")
            return render_template("student/otp.html"), 429

    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        sid = student_id_for(session["user_id"], cursor)
        if not sid:
            abort(404)

        if request.method == "GET":
            requested_session = request.args.get("session_id", "")
            method = request.args.get("verification_method", "")
            if method not in {"qr", "face"}:
                method = (
                    "qr" if session.get("pending_qr_session_id")
                    else "face"
                )
            if method == "qr" and not session.get("pending_qr_session_id"):
                method = "face"
            return render_template(
                "student/otp.html",
                session_id=requested_session or session.get("pending_qr_session_id", ""),
                verification_method=method,
            )

        try:
            session_id = int(request.form.get("session_id", ""))
        except (TypeError, ValueError):
            flash("Enter a valid session ID.", "danger")
            return redirect(url_for("student_verify_otp"))

        verification_method = request.form.get("verification_method", "face").strip().lower()
        if verification_method not in {"qr", "face"}:
            flash("Choose QR or Face as your additional verification method.", "danger")
            return redirect(url_for("student_verify_otp"))

        if verification_method == "qr":
            if session.get("pending_qr_session_id") != session_id:
                flash("Scan the teacher's QR code before selecting QR verification.", "danger")
                return redirect(url_for("student_scan"))
        # Face mode deliberately does not require a QR scan. Session ID + OTP
        # establishes the session; the live face check is the second factor.

        otp = request.form.get("otp", "").strip()
        if not otp.isdigit() or len(otp) != 6:
            flash("Enter a valid six-digit OTP.", "danger")
            return redirect(url_for("student_verify_otp", verification_method=verification_method))

        cursor.execute("""
            SELECT
                ats.session_id, ats.subject_id, ats.class_id,
                ats.session_status, ats.qr_expires_at,
                o.otp_id, o.otp_hash, o.expires_at,
                (ats.qr_expires_at <= NOW() OR o.expires_at <= NOW()) AS is_expired
            FROM attendance_sessions ats
            JOIN attendance_otps o ON o.session_id=ats.session_id
            WHERE ats.session_id=%s
            ORDER BY o.otp_id DESC
            LIMIT 1
            FOR UPDATE
        """, (session_id,))
        otp_row = cursor.fetchone()

        if not otp_row:
            db.rollback()
            flash("Invalid session ID or OTP.", "danger")
            return redirect(url_for("student_verify_otp", verification_method=verification_method))

        if otp_row["session_status"] != "active" or otp_row["is_expired"]:
            db.rollback()
            flash("OTP or attendance session has expired.", "danger")
            return redirect(url_for("student_verify_otp", verification_method=verification_method))

        cursor.execute("""
            SELECT enrollment_id FROM enrollments
            WHERE student_id=%s AND subject_id=%s AND class_id=%s
            LIMIT 1
        """, (sid, otp_row["subject_id"], otp_row["class_id"]))
        if not cursor.fetchone():
            db.rollback()
            flash("You are not enrolled in this class.", "danger")
            return redirect(url_for("student_verify_otp", verification_method=verification_method))

        cursor.execute("""
            INSERT IGNORE INTO attendance_otp_attempts(otp_id, student_id, attempts)
            VALUES (%s, %s, 0)
        """, (otp_row["otp_id"], sid))
        cursor.execute("""
            SELECT attempt_id, attempts, consumed_at FROM attendance_otp_attempts WHERE otp_id=%s AND student_id=%s FOR UPDATE
        """, (otp_row["otp_id"], sid))
        attempt = cursor.fetchone()

        if attempt["consumed_at"] is not None:
            db.rollback()
            flash("This OTP has already been used for your account.", "warning")
            return redirect(url_for("student_attendance"))
        if int(attempt["attempts"]) >= 5:
            db.rollback()
            flash("Maximum OTP attempts reached for this session.", "danger")
            return redirect(url_for("student_verify_otp", verification_method=verification_method))

        if not check_password_hash(otp_row["otp_hash"], otp):
            cursor.execute("""
                UPDATE attendance_otp_attempts SET attempts=attempts+1
                WHERE attempt_id=%s
            """, (attempt["attempt_id"],))
            db.commit()
            remaining = 4 - int(attempt["attempts"])
            flash(f"Incorrect OTP. Remaining attempts: {remaining}.", "danger")
            return redirect(url_for("student_verify_otp", verification_method=verification_method))

        cursor.execute("SELECT attendance_id FROM attendance_records WHERE session_id=%s AND student_id=%s", (session_id, sid))
        if cursor.fetchone():
            db.rollback()
            flash("Attendance already recorded for this session.", "warning")
            return redirect(url_for("student_attendance"))

        if verification_method == "qr":
            # QR scan + OTP is a complete valid factor pair.
            cursor.execute("""
                INSERT INTO attendance_records
                    (session_id, student_id, attendance_status, qr_verified,
                     face_verified, face_confidence, verification_result, attendance_method)
                VALUES (%s, %s, 'present', TRUE, FALSE, NULL, 'genuine', 'qr')
            """, (session_id, sid))
            add_notification(
                cursor,
                session["user_id"],
                "Attendance marked: Present",
                f"Your attendance for session #{session_id} was marked Present after QR and OTP verification.",
                "attendance",
            )
            cursor.execute("""
                UPDATE attendance_otp_attempts SET consumed_at=NOW()
                WHERE attempt_id=%s
            """, (attempt["attempt_id"],))
            db.commit()
            session.pop("pending_qr_session_id", None)
            session.pop("pending_face_session_id", None)
            session.pop("pending_face_otp_id", None)
            flash("OTP and QR verified. Attendance marked successfully!", "success")
            return redirect(url_for("student_attendance"))

        # OTP is verified, but attendance is NOT marked until Face succeeds.
        session["pending_face_session_id"] = int(session_id)
        session["pending_face_otp_id"] = int(otp_row["otp_id"])
        db.commit()
        return redirect(url_for("face_verify"))

    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable. Attendance was not marked.", "danger")
        return redirect(url_for("student_verify_otp"))
    except Exception as exc:
        if db:
            db.rollback()
        if exc.__class__.__name__ == "IntegrityError":
            flash("Attendance has already been recorded.", "warning")
            return redirect(url_for("student_attendance"))
        logger.exception("Student OTP verification failed")
        flash("OTP verification failed. Please try again.", "danger")
        return redirect(url_for("student_verify_otp"))
    finally:
        close_db(cursor, db)


@app.route("/student/face/verify", methods=["GET", "POST"])
@login_required("student")
def face_verify():
    if request.method == "POST" and not sensitive_limiter.allow("face-verify", request.remote_addr, str(session.get("user_id"))):
        flash("Too many face verification attempts. Try again in 15 minutes.", "danger")
        return render_template("student/face_verify.html"), 429

    pending_id = session.get("pending_face_session_id")
    pending_otp_id = session.get("pending_face_otp_id")
    if not pending_id or not pending_otp_id:
        flash("Verify the teacher's OTP first before Face Verification.", "danger")
        return redirect(url_for("student_verify_otp", verification_method="face"))

    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        sid = student_id_for(session["user_id"], cursor)
        if not sid:
            abort(404)

        cursor.execute("""
            SELECT ats.session_id, ats.subject_id, ats.class_id,
                   ats.session_status, ats.qr_expires_at,
                   o.otp_id, o.expires_at,
                   (ats.qr_expires_at <= NOW() OR o.expires_at <= NOW()) AS is_expired
            FROM attendance_sessions ats
            JOIN attendance_otps o ON o.session_id=ats.session_id
            WHERE ats.session_id=%s AND o.otp_id=%s
            LIMIT 1
            FOR UPDATE
        """, (pending_id, pending_otp_id))
        pending = cursor.fetchone()
        if (not pending or pending["session_status"] != "active"
                or pending["is_expired"]):
            session.pop("pending_face_session_id", None)
            session.pop("pending_face_otp_id", None)
            flash("OTP or attendance session expired. Please start again.", "danger")
            return redirect(url_for("student_verify_otp", verification_method="face"))

        cursor.execute("""
            SELECT fp.face_embedding, fp.is_verified,
                   ats.subject_id, ats.class_id, ats.session_status,
                   ats.qr_expires_at,
                   (ats.qr_expires_at <= NOW() OR o.expires_at <= NOW()) AS is_expired
            FROM face_profiles fp
            JOIN students s ON fp.student_id=s.student_id
            JOIN attendance_sessions ats ON ats.session_id=%s
            JOIN attendance_otps o ON o.session_id=ats.session_id AND o.otp_id=%s
            JOIN enrollments e ON e.student_id=s.student_id
               AND e.subject_id=ats.subject_id AND e.class_id=ats.class_id
            WHERE s.student_id=%s
            LIMIT 1
        """, (pending_id, pending_otp_id, sid))
        data = cursor.fetchone()
        if not data or not data["is_verified"]:
            flash("Register your face before attendance verification.", "danger")
            return redirect(url_for("face_register"))
        if data["session_status"] != "active" or data["is_expired"]:
            session.pop("pending_face_session_id", None)
            session.pop("pending_face_otp_id", None)
            flash("OTP or attendance session expired. Please start again.", "danger")
            return redirect(url_for("student_verify_otp", verification_method="face"))

        cursor.execute("""
            SELECT attempt_id, consumed_at, attempts
            FROM attendance_otp_attempts
            WHERE otp_id=%s AND student_id=%s
            FOR UPDATE
        """, (pending_otp_id, sid))
        attempt = cursor.fetchone()
        if not attempt or attempt["consumed_at"] is not None or int(attempt["attempts"]) >= 5:
            db.rollback()
            session.pop("pending_face_session_id", None)
            session.pop("pending_face_otp_id", None)
            flash("This OTP is no longer available. Please start again.", "danger")
            return redirect(url_for("student_verify_otp", verification_method="face"))

        if request.method == "GET":
            return render_template("student/face_verify.html", session_id=pending_id)

        probe, _ = encode_uploaded_face(request.files.get("face_image"))
        matched, confidence = compare_face(data["face_embedding"], probe)
        if not matched:
            db.rollback()
            flash("Face verification failed. Try again before the OTP or session expires.", "danger")
            return redirect(url_for("face_verify"))

        cursor.execute("""
            INSERT INTO attendance_records
                (session_id, student_id, attendance_status, qr_verified,
                 face_verified, face_confidence, verification_result, attendance_method)
            VALUES (%s, %s, 'present', FALSE, TRUE, %s, 'genuine', 'face')
        """, (pending_id, sid, confidence))
        add_notification(
            cursor,
            session["user_id"],
            "Attendance marked: Present",
            f"Your attendance for session #{pending_id} was marked Present after Face and OTP verification.",
            "attendance",
        )
        cursor.execute("""
            UPDATE attendance_otp_attempts SET consumed_at=NOW()
            WHERE attempt_id=%s
        """, (attempt["attempt_id"],))
        db.commit()
        session.pop("pending_qr_session_id", None)
        session.pop("pending_face_session_id", None)
        session.pop("pending_face_otp_id", None)
        flash("OTP and Face verified. Attendance marked successfully!", "success")
        return redirect(url_for("student_attendance"))

    except FaceModuleUnavailable as exc:
        if db:
            db.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("face_verify"))
    except FaceValidationError as exc:
        if db:
            db.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("face_verify"))
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable. Attendance was not marked.", "danger")
        return redirect(url_for("face_verify"))
    except Exception as exc:
        if db:
            db.rollback()
        if exc.__class__.__name__ == "IntegrityError":
            session.pop("pending_face_session_id", None)
            session.pop("pending_face_otp_id", None)
            flash("Attendance has already been recorded.", "warning")
            return redirect(url_for("student_attendance"))
        logger.exception("Attendance Face verification failed")
        flash("Face verification could not be completed. Please try again.", "danger")
        return redirect(url_for("face_verify"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/dashboard")
@login_required("teacher")
def teacher_dashboard():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        cursor.execute(
            "SELECT teacher_id,employee_id,full_name,department FROM teachers WHERE user_id=%s",
            (session["user_id"],),
        )
        teacher = cursor.fetchone()
        if not teacher:
            abort(404)
        tid = teacher["teacher_id"]
        cursor.execute(
            "SELECT COUNT(DISTINCT e.student_id) total_students FROM teacher_subject_assignments tsa JOIN enrollments e ON e.subject_id=tsa.subject_id AND e.class_id=tsa.class_id WHERE tsa.teacher_id=%s",
            (tid,),
        )
        total = cursor.fetchone()["total_students"] or 0
        cursor.execute(
            "SELECT COUNT(*) active_classes FROM attendance_sessions WHERE teacher_id=%s AND session_status='active' AND qr_expires_at>NOW()",
            (tid,),
        )
        active = cursor.fetchone()["active_classes"] or 0
        cursor.execute(
            "SELECT COUNT(*) todays_sessions FROM attendance_sessions WHERE teacher_id=%s AND session_date=CURDATE()",
            (tid,),
        )
        today = cursor.fetchone()["todays_sessions"] or 0
        cursor.execute(
            "SELECT COUNT(*) total_records,COALESCE(SUM(attendance_status IN ('present','late')),0) present_records FROM attendance_records ar JOIN attendance_sessions ats ON ar.session_id=ats.session_id WHERE ats.teacher_id=%s",
            (tid,),
        )
        stats = cursor.fetchone()
        rate = (
            round(stats["present_records"] * 100 / stats["total_records"], 2)
            if stats["total_records"]
            else None
        )
        cursor.execute(
            "SELECT ats.session_date,ats.start_time,ats.session_status,sub.subject_name FROM attendance_sessions ats JOIN subjects sub ON ats.subject_id=sub.subject_id WHERE ats.teacher_id=%s ORDER BY ats.session_id DESC LIMIT 10",
            (tid,),
        )
        recent = cursor.fetchall()
        return render_template(
            "teacher/dashboard.html",
            teacher=teacher,
            total_students=total,
            active_classes=active,
            todays_sessions=today,
            attendance_rate=rate,
            recent_sessions=recent,
            ai_alerts=[],
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("login"))
    finally:
        close_db(cursor, db)


def _teacher_roster_data(cursor, teacher_id):
    """Fetch roster rows and assignment metadata for one teacher (read-only)."""
    cursor.execute(
        """
        SELECT DISTINCT
            s.student_id,
            s.roll_number,
            s.full_name,
            s.course,
            s.semester AS student_semester,
            s.section AS student_section,
            u.email,
            sub.subject_code,
            sub.subject_name,
            c.class_name,
            c.semester AS class_semester,
            c.section AS class_section,
            c.academic_year
        FROM teacher_subject_assignments tsa
        JOIN enrollments e
          ON e.subject_id = tsa.subject_id
         AND e.class_id = tsa.class_id
        JOIN students s ON s.student_id = e.student_id
        JOIN users u ON u.user_id = s.user_id
        JOIN subjects sub ON sub.subject_id = tsa.subject_id
        JOIN class_sections c ON c.class_id = tsa.class_id
        WHERE tsa.teacher_id = %s
        ORDER BY c.semester, c.section, sub.subject_name, s.roll_number
    """,
        (teacher_id,),
    )
    students = cursor.fetchall()

    cursor.execute(
        """
        SELECT DISTINCT
            tsa.class_id, tsa.subject_id,
            sub.subject_code, sub.subject_name,
            c.class_name, c.semester, c.section, c.academic_year
        FROM teacher_subject_assignments tsa
        JOIN subjects sub ON sub.subject_id = tsa.subject_id
        JOIN class_sections c ON c.class_id = tsa.class_id
        WHERE tsa.teacher_id = %s
        ORDER BY c.semester, c.section, sub.subject_name
    """,
        (teacher_id,),
    )
    assignments = cursor.fetchall()
    return students, assignments


def _filter_teacher_roster(students, filters):
    """Apply the same validated filters to the on-screen roster and Excel export."""
    query = (filters.get("q") or "").strip().casefold()
    course = (filters.get("course") or "").strip()
    semester = (filters.get("semester") or "").strip()
    section = (filters.get("section") or "").strip()
    subject = (filters.get("subject") or "").strip()

    filtered = []
    for row in students:
        if query:
            searchable = " ".join(
                str(row.get(key) or "") for key in ("roll_number", "full_name", "email")
            ).casefold()
            if query not in searchable:
                continue
        if course and str(row.get("course") or "") != course:
            continue
        if semester and str(row.get("class_semester") or "") != semester:
            continue
        if section and str(row.get("class_section") or "") != section:
            continue
        if subject and str(row.get("subject_code") or "") != subject:
            continue
        filtered.append(row)
    return filtered


@app.route("/teacher/students")
@login_required("teacher")
def teacher_student_roster():
    """Show searchable, filterable students enrolled in this teacher's assigned classes."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        if not tid:
            abort(404)

        students, assignments = _teacher_roster_data(cursor, tid)
        filters = {
            "q": request.args.get("q", ""),
            "course": request.args.get("course", ""),
            "semester": request.args.get("semester", ""),
            "section": request.args.get("section", ""),
            "subject": request.args.get("subject", ""),
        }

        # Only allow filter values that actually belong to this teacher's roster.
        allowed_courses = sorted(
            {str(row.get("course") or "") for row in students if row.get("course")}
        )
        allowed_semesters = sorted(
            {
                str(row.get("semester"))
                for row in assignments
                if row.get("semester") is not None
            }
        )
        allowed_sections = sorted(
            {str(row.get("section") or "") for row in assignments if row.get("section")}
        )
        allowed_subjects = sorted(
            {
                str(row.get("subject_code") or "")
                for row in assignments
                if row.get("subject_code")
            }
        )

        if filters["course"] not in allowed_courses:
            filters["course"] = ""
        if filters["semester"] not in allowed_semesters:
            filters["semester"] = ""
        if filters["section"] not in allowed_sections:
            filters["section"] = ""
        if filters["subject"] not in allowed_subjects:
            filters["subject"] = ""

        filtered_students = _filter_teacher_roster(students, filters)
        return render_template(
            "teacher/student_roster.html",
            students=filtered_students,
            assignments=assignments,
            total_students=len({row["student_id"] for row in students}),
            filtered_total=len({row["student_id"] for row in filtered_students}),
            filters=filters,
            courses=allowed_courses,
            semesters=allowed_semesters,
            sections=allowed_sections,
            subjects=allowed_subjects,
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/students/export")
@login_required("teacher")
def teacher_student_roster_export():
    """Export the current teacher roster using the same search and filters as the page."""
    db = cursor = None
    try:
        from openpyxl import Workbook

        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        if not tid:
            abort(404)

        students, _assignments = _teacher_roster_data(cursor, tid)
        filters = {
            "q": request.args.get("q", ""),
            "course": request.args.get("course", ""),
            "semester": request.args.get("semester", ""),
            "section": request.args.get("section", ""),
            "subject": request.args.get("subject", ""),
        }
        filtered_students = _filter_teacher_roster(students, filters)

        wb = Workbook()
        ws = wb.active
        ws.title = "Student Roster"
        ws.append(
            [
                "Roll Number",
                "Student Name",
                "Email",
                "Course",
                "Semester",
                "Section",
                "Subject Code",
                "Subject Name",
                "Class Name",
                "Academic Year",
            ]
        )
        for row in filtered_students:
            ws.append(
                [
                    row.get("roll_number"),
                    row.get("full_name"),
                    row.get("email"),
                    row.get("course"),
                    row.get("class_semester"),
                    row.get("class_section"),
                    row.get("subject_code"),
                    row.get("subject_name"),
                    row.get("class_name"),
                    row.get("academic_year"),
                ]
            )
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for column_cells in ws.columns:
            max_length = max(
                (len(str(cell.value or "")) for cell in column_cells), default=0
            )
            ws.column_dimensions[column_cells[0].column_letter].width = min(
                max(max_length + 2, 12), 32
            )

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return send_file(
            output,
            as_attachment=True,
            download_name="AttendAI_Student_Roster.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/students/template")
@login_required("teacher")
def teacher_student_template():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Students"
    ws.append(["roll_number", "full_name", "email", "course", "semester", "section"])
    ws.append(
        ["BCA001", "Example Student", "student@example.edu", "BCA AI & DS", 5, "A"]
    )
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="AttendAI_Students_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/teacher/students/import", methods=["GET", "POST"])
@login_required("teacher")
def teacher_import_students():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        if not tid:
            abort(404)
        cursor.execute(
            """SELECT tsa.subject_id,tsa.class_id,sub.subject_code,sub.subject_name,
                          c.class_name,c.semester,c.section,c.academic_year
                          FROM teacher_subject_assignments tsa
                          JOIN subjects sub ON sub.subject_id=tsa.subject_id
                          JOIN class_sections c ON c.class_id=tsa.class_id
                          WHERE tsa.teacher_id=%s ORDER BY c.semester,c.section,sub.subject_name""",
            (tid,),
        )
        assignments = cursor.fetchall()
        if request.method == "GET":
            return render_template(
                "teacher/import_students.html", assignments=assignments
            )
        upload = request.files.get("excel_file")
        try:
            assignment_parts = request.form.get("assignment_id", "").split(":")
            assignment_key = (int(assignment_parts[0]), int(assignment_parts[1]))
        except (ValueError, IndexError):
            assignment_key = (0, 0)
        assignment = next(
            (
                a
                for a in assignments
                if (a["class_id"], a["subject_id"]) == assignment_key
            ),
            None,
        )
        if not upload or not upload.filename.lower().endswith(".xlsx"):
            flash("Please upload a valid .xlsx student roster.", "danger")
            return redirect(url_for("teacher_import_students"))
        if not assignment:
            abort(403)
        rows = read_excel_rows(upload)
        valid_rows, errors = validate_student_rows(rows, assignment)
        if errors:
            return render_template(
                "teacher/import_result.html",
                title="Student import validation",
                errors=errors,
                imported=0,
                credentials=[],
            )
        credentials = []
        created = 0
        enrolled = 0
        try:
            for item in valid_rows:
                cursor.execute(
                    "SELECT student_id,user_id FROM students WHERE roll_number=%s",
                    (item["roll_number"],),
                )
                student = cursor.fetchone()
                if student:
                    sid = student["student_id"]
                    cursor.execute(
                        "SELECT full_name,course,semester,section FROM students WHERE student_id=%s",
                        (sid,),
                    )
                    existing_profile = cursor.fetchone()
                    if (
                        existing_profile["semester"] != item["semester"]
                        or str(existing_profile["section"]).casefold()
                        != item["section"].casefold()
                    ):
                        raise ValueError(
                            f"Roll number {item['roll_number']} is already registered in a different semester/section."
                        )
                    cursor.execute(
                        "SELECT email FROM users WHERE user_id=%s",
                        (student["user_id"],),
                    )
                    linked = cursor.fetchone()
                    if not linked or linked["email"].lower() != item["email"]:
                        raise ValueError(
                            f"Roll number {item['roll_number']} is already linked to a different email."
                        )
                else:
                    cursor.execute(
                        "SELECT user_id FROM users WHERE email=%s", (item["email"],)
                    )
                    if cursor.fetchone():
                        raise ValueError(
                            f"Email already belongs to another account: {item['email']}"
                        )
                    username = re.sub(r"[^A-Za-z0-9_.-]", "", item["roll_number"])[:50]
                    cursor.execute(
                        "SELECT user_id FROM users WHERE username=%s", (username,)
                    )
                    if cursor.fetchone():
                        raise ValueError(
                            f"Username already exists for roll number: {item['roll_number']}"
                        )
                    password = secrets.token_urlsafe(12)
                    cursor.execute(
                        "INSERT INTO users(username,email,password_hash,role,must_change_password) VALUES(%s,%s,%s,'student',TRUE)",
                        (username, item["email"], generate_password_hash(password)),
                    )
                    uid = cursor.lastrowid
                    cursor.execute(
                        """INSERT INTO students(user_id,roll_number,full_name,course,semester,section)
                                      VALUES(%s,%s,%s,%s,%s,%s)""",
                        (
                            uid,
                            item["roll_number"],
                            item["full_name"],
                            item["course"],
                            item["semester"],
                            item["section"],
                        ),
                    )
                    sid = cursor.lastrowid
                    created += 1
                    credentials.append(
                        {
                            "username": username,
                            "email": item["email"],
                            "temporary_password": password,
                        }
                    )
                cursor.execute(
                    "INSERT IGNORE INTO enrollments(student_id,subject_id,class_id) VALUES(%s,%s,%s)",
                    (sid, assignment["subject_id"], assignment["class_id"]),
                )
                enrolled += cursor.rowcount
            db.commit()
        except Exception:
            db.rollback()
            raise
        return render_template(
            "teacher/import_result.html",
            title="Student import complete",
            errors=[],
            imported=created,
            enrolled=enrolled,
            credentials=credentials,
        )
    except ValueError as exc:
        if db:
            db.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("teacher_import_students"))
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_dashboard"))
    except Exception:
        if db:
            db.rollback()
        logger.exception("Student roster import failed")
        flash("Student import failed. No changes were saved.", "danger")
        return redirect(url_for("teacher_import_students"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/qr", methods=["GET", "POST"])
@login_required("teacher")
def teacher_qr():
    db = cursor = None
    generated_otp = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        if not tid:
            abort(404)

        cursor.execute(
            """SELECT sub.subject_id,sub.subject_code,sub.subject_name,c.class_id,c.class_name,c.semester,c.section,c.academic_year
          FROM teacher_subject_assignments tsa JOIN subjects sub ON tsa.subject_id=sub.subject_id
          JOIN class_sections c ON tsa.class_id=c.class_id WHERE tsa.teacher_id=%s
          ORDER BY sub.subject_name,c.semester,c.section""",
            (tid,),
        )
        classes = cursor.fetchall()

        if request.method == "POST":
            action = request.form.get("action", "create_session")
            if action == "create_session":
                try:
                    subject_id = int(request.form.get("subject_id", ""))
                    class_id = int(request.form.get("class_id", ""))
                except ValueError:
                    flash("Select a valid subject and class.", "danger")
                    return redirect(url_for("teacher_qr"))

                valid = any(
                    int(x["subject_id"]) == subject_id and int(x["class_id"]) == class_id
                    for x in classes
                )
                if not valid:
                    abort(403)

                token = secrets.token_urlsafe(32)
                cursor.execute(
                    "UPDATE attendance_sessions SET session_status='expired' WHERE teacher_id=%s AND session_status='active'",
                    (tid,),
                )
                cursor.execute(
                    """INSERT INTO attendance_sessions(teacher_id,subject_id,class_id,session_date,start_time,qr_token,qr_expires_at,session_status)
                  VALUES(%s,%s,%s,CURDATE(),CURTIME(),%s,DATE_ADD(NOW(), INTERVAL 5 MINUTE),'active')""",
                    (tid, subject_id, class_id, token),
                )
                session_id = cursor.lastrowid
                flash("Attendance session created. QR and OTP are available on this page.", "success")
                action = "generate_otp"
            elif action == "refresh_otp":
                try:
                    session_id = int(request.form.get("session_id", ""))
                except ValueError:
                    abort(400)
                cursor.execute(
                    """SELECT session_id FROM attendance_sessions
                       WHERE session_id=%s AND teacher_id=%s AND session_status='active' AND qr_expires_at>NOW()
                       FOR UPDATE""",
                    (session_id, tid),
                )
                if not cursor.fetchone():
                    flash("This attendance session has expired or is inactive.", "danger")
                    return redirect(url_for("teacher_qr"))
                action = "generate_otp"
            else:
                abort(400)

            if action == "generate_otp":
                generated_otp = f"{secrets.randbelow(1000000):06d}"
                otp_hash = generate_password_hash(generated_otp)
                cursor.execute("DELETE FROM attendance_otps WHERE session_id=%s", (session_id,))
                cursor.execute(
                    """INSERT INTO attendance_otps(session_id, otp_hash, expires_at, created_by_teacher_id)
                       SELECT session_id, %s, LEAST(DATE_ADD(NOW(), INTERVAL 120 SECOND), qr_expires_at), %s
                       FROM attendance_sessions
                       WHERE session_id=%s AND teacher_id=%s AND session_status='active' AND qr_expires_at>NOW()""",
                    (otp_hash, tid, session_id, tid),
                )
                if cursor.rowcount != 1:
                    db.rollback()
                    flash("Session expired. Generate a new attendance session.", "danger")
                    return redirect(url_for("teacher_qr"))
            db.commit()

        cursor.execute(
            """SELECT ats.session_id,ats.qr_token,ats.qr_expires_at,ats.session_status,sub.subject_code,sub.subject_name,
          c.class_name,c.semester,c.section FROM attendance_sessions ats JOIN subjects sub ON ats.subject_id=sub.subject_id
          JOIN class_sections c ON ats.class_id=c.class_id WHERE ats.teacher_id=%s AND ats.session_status='active'
          AND ats.qr_expires_at>NOW() ORDER BY ats.session_id DESC LIMIT 1""",
            (tid,),
        )
        active_session = cursor.fetchone()
        qr_image = None
        if active_session:
            target = f"{Config.APP_BASE_URL}{url_for('student_scan')}?token={active_session['qr_token']}"
            qr = qrcode.QRCode(version=None, box_size=8, border=4)
            qr.add_data(target)
            qr.make(fit=True)
            image = qr.make_image()
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            qr_image = base64.b64encode(buf.getvalue()).decode("ascii")

        return render_template(
            "teacher/qr.html",
            classes=classes,
            qr_image=qr_image,
            active_session=active_session,
            generated_otp=generated_otp,
        )
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_dashboard"))
    except Exception:
        if db:
            db.rollback()
        logger.exception("Teacher attendance session generation failed")
        flash("Attendance session could not be generated. Please try again.", "danger")
        return redirect(url_for("teacher_dashboard"))
    finally:
        close_db(cursor, db)

@app.route("/teacher/session/<int:session_id>/otp", methods=["GET", "POST"])
@login_required("teacher")
def teacher_generate_otp(session_id):
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)

        tid = teacher_id_for(session["user_id"], cursor)
        if not tid:
            abort(404)

        cursor.execute("""
            SELECT session_id, qr_expires_at, session_status
            FROM attendance_sessions
            WHERE session_id=%s AND teacher_id=%s
            LIMIT 1
            FOR UPDATE
        """, (session_id, tid))

        attendance_session = cursor.fetchone()

        if not attendance_session:
            abort(404)

        cursor.execute("""
            SELECT session_id
            FROM attendance_sessions
            WHERE session_id=%s
              AND teacher_id=%s
              AND session_status='active'
              AND qr_expires_at > NOW()
        """, (session_id, tid))

        active = cursor.fetchone()

        if not active:
            flash("This attendance session has expired or is inactive.", "danger")
            return redirect(url_for("teacher_qr"))

        generated_otp = None

        if request.method == "POST":
            generated_otp = f"{secrets.randbelow(1000000):06d}"
            otp_hash = generate_password_hash(generated_otp)

            # Invalidate previous OTPs for this session.
            cursor.execute("""
                DELETE FROM attendance_otps
                WHERE session_id=%s
            """, (session_id,))

            # OTP cannot remain valid beyond the attendance session.
            cursor.execute("""
                INSERT INTO attendance_otps
                    (session_id, otp_hash, expires_at, created_by_teacher_id)
                SELECT session_id, %s,
                       LEAST(DATE_ADD(NOW(), INTERVAL 120 SECOND), qr_expires_at),
                       %s
                FROM attendance_sessions
                WHERE session_id=%s
                  AND teacher_id=%s
                  AND session_status='active'
                  AND qr_expires_at > NOW()
            """, (otp_hash, tid, session_id, tid))

            if cursor.rowcount != 1:
                db.rollback()
                flash("Session expired. Generate a new attendance session.", "danger")
                return redirect(url_for("teacher_qr"))

            db.commit()
            flash("New attendance OTP generated successfully.", "success")

        return render_template(
            "teacher/otp.html",
            session_id=session_id,
            generated_otp=generated_otp
        )

    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_qr"))

    except Exception:
        if db:
            db.rollback()
        logger.exception("Teacher OTP generation failed")
        flash("OTP could not be generated. Please try again.", "danger")
        return redirect(url_for("teacher_qr"))

    finally:
        close_db(cursor, db)

def _finalize_expired_teacher_sessions(cursor, teacher_id):
    """Finalize sessions after the 5-minute QR window when teacher workspace is accessed."""
    cursor.execute(
        """SELECT session_id FROM attendance_sessions
           WHERE teacher_id=%s AND session_status IN ('active','expired') AND qr_expires_at<=NOW()
           ORDER BY session_id""", (teacher_id,)
    )
    expired = [int(row["session_id"]) for row in cursor.fetchall()]
    for sid in expired:
        cursor.execute(
            """UPDATE attendance_sessions SET session_status='completed', end_time=COALESCE(end_time,CURTIME())
               WHERE session_id=%s AND teacher_id=%s AND session_status IN ('active','expired') AND qr_expires_at<=NOW()""",
            (sid, teacher_id),
        )
        if cursor.rowcount:
            cursor.execute(
                """INSERT IGNORE INTO attendance_records
                   (session_id,student_id,attendance_status,qr_verified,face_verified)
                   SELECT %s,e.student_id,'absent',FALSE,FALSE FROM enrollments e
                   JOIN attendance_sessions ats ON ats.class_id=e.class_id AND ats.subject_id=e.subject_id
                   LEFT JOIN attendance_records ar ON ar.session_id=%s AND ar.student_id=e.student_id
                   WHERE ats.session_id=%s AND ar.attendance_id IS NULL""", (sid,sid,sid)
            )
    return len(expired)


@app.route("/teacher/live-attendance")
@login_required("teacher")
def teacher_live_attendance():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        finalized_count = _finalize_expired_teacher_sessions(cursor, tid)
        if finalized_count:
            db.commit()
        cursor.execute(
            """SELECT ats.session_id,
          CASE WHEN ats.session_status='active' AND ats.qr_expires_at<=NOW() THEN 'expired' ELSE ats.session_status END AS session_status,
          sub.subject_name,c.class_name,c.semester,c.section,ats.session_date,
          COUNT(ar.attendance_id) marked_count FROM attendance_sessions ats JOIN subjects sub ON ats.subject_id=sub.subject_id
          JOIN class_sections c ON ats.class_id=c.class_id LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id
          WHERE ats.teacher_id=%s GROUP BY ats.session_id,ats.session_status,ats.qr_expires_at,sub.subject_name,c.class_name,c.semester,c.section,ats.session_date
          ORDER BY ats.session_id DESC LIMIT 20""",
            (tid,),
        )
        sessions = cursor.fetchall()
        return render_template("teacher/live_attendance.html", sessions=sessions)
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/sessions/finalize-expired", methods=["POST"])
@login_required("teacher")
def teacher_finalize_expired_sessions():
    """Polling endpoint: closes expired sessions and inserts absent records."""
    db = cursor = None
    try:
        db = db_or_error(); cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        count = _finalize_expired_teacher_sessions(cursor, tid)
        db.commit()
        return jsonify(success=True, finalized=count)
    except Exception:
        if db: db.rollback()
        logger.exception("Expired session finalization poll failed")
        return jsonify(success=False, error="Unable to finalize expired sessions."), 500
    finally:
        close_db(cursor, db)


@app.route("/teacher/session/<int:session_id>/corrections")
@login_required("teacher")
def teacher_session_corrections(session_id):
    db = cursor = None
    try:
        db = db_or_error(); cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """SELECT ats.session_id, sub.subject_name, c.class_name, c.semester, c.section, ats.session_date
               FROM attendance_sessions ats JOIN subjects sub ON sub.subject_id=ats.subject_id
               JOIN class_sections c ON c.class_id=ats.class_id
               WHERE ats.session_id=%s AND ats.teacher_id=%s LIMIT 1""", (session_id, tid)
        )
        sess = cursor.fetchone()
        if not sess: abort(404)
        cursor.execute(
            """SELECT s.student_id,s.roll_number,s.full_name,COALESCE(ar.attendance_status,'absent') attendance_status
               FROM enrollments e JOIN students s ON s.student_id=e.student_id
               LEFT JOIN attendance_records ar ON ar.student_id=s.student_id AND ar.session_id=%s
               WHERE e.class_id=(SELECT class_id FROM attendance_sessions WHERE session_id=%s)
                 AND e.subject_id=(SELECT subject_id FROM attendance_sessions WHERE session_id=%s)
               ORDER BY s.roll_number""", (session_id,session_id,session_id)
        )
        return render_template("teacher/attendance_corrections.html", session_info=sess, students=cursor.fetchall())
    except RuntimeError:
        flash("Database unavailable.", "danger"); return redirect(url_for("teacher_live_attendance"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/session/<int:session_id>/attendance.xlsx")
@login_required("teacher")
def teacher_session_attendance_export(session_id):
    """Download one teacher-owned session attendance with status color coding."""
    db = cursor = None
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """SELECT ats.session_id, ats.session_date, sub.subject_code, sub.subject_name,
                      c.class_name, c.semester, c.section
               FROM attendance_sessions ats
               JOIN subjects sub ON sub.subject_id=ats.subject_id
               JOIN class_sections c ON c.class_id=ats.class_id
               WHERE ats.session_id=%s AND ats.teacher_id=%s LIMIT 1""",
            (session_id, tid),
        )
        sess = cursor.fetchone()
        if not sess:
            abort(404)
        cursor.execute(
            """SELECT s.roll_number, s.full_name, u.email,
                      COALESCE(ar.attendance_status, 'absent') AS attendance_status,
                      ar.marked_at, ar.qr_verified, ar.face_verified
               FROM enrollments e
               JOIN students s ON s.student_id=e.student_id
               JOIN users u ON u.user_id=s.user_id
               LEFT JOIN attendance_records ar ON ar.student_id=s.student_id AND ar.session_id=%s
               WHERE e.class_id=(SELECT class_id FROM attendance_sessions WHERE session_id=%s)
                 AND e.subject_id=(SELECT subject_id FROM attendance_sessions WHERE session_id=%s)
               ORDER BY s.roll_number""",
            (session_id, session_id, session_id),
        )
        rows = cursor.fetchall()
        wb = Workbook()
        ws = wb.active
        ws.title = "Attendance"
        ws.append(["Roll Number", "Student Name", "Email", "Attendance Status", "Marked At", "QR Verified", "Face Verified"])
        for row in rows:
            ws.append([row["roll_number"], row["full_name"], row["email"], row["attendance_status"].title(), row["marked_at"].strftime("%Y-%m-%d %H:%M:%S") if row.get("marked_at") else "—", "Yes" if row.get("qr_verified") else "No", "Yes" if row.get("face_verified") else "No"])
            cell = ws.cell(ws.max_row, 4)
            status = (row.get("attendance_status") or "").lower()
            color = {"present":"C6EFCE", "late":"FFEB9C", "absent":"FFC7CE", "rejected":"D9D9D9", "teacher_approved":"BDD7EE"}.get(status, "FFFFFF")
            cell.fill = PatternFill("solid", fgColor=color)
            cell.font = Font(bold=True, color="333333")
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="243B53")
            cell.alignment = Alignment(horizontal="center")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for col in ws.columns:
            width = max(len(str(c.value or "")) for c in col) + 2
            ws.column_dimensions[col[0].column_letter].width = min(max(width, 12), 36)
        output = io.BytesIO(); wb.save(output); output.seek(0)
        safe_date = str(sess["session_date"])
        filename = f"AttendAI_Attendance_{session_id}_{safe_date}.xlsx"
        return send_file(output, as_attachment=True, download_name=filename,
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_live_attendance"))
    except Exception:
        logger.exception("Attendance Excel export failed for session_id=%s", session_id)
        flash("Attendance Excel export failed.", "danger")
        return redirect(url_for("teacher_live_attendance"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/reports")
@login_required("teacher")
def teacher_reports():
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """SELECT sub.subject_code,sub.subject_name,COUNT(ar.attendance_id) total_records,
          COALESCE(SUM(ar.attendance_status IN ('present','late')),0) present_records,
          COALESCE(SUM(ar.attendance_status='absent'),0) absent_records
          FROM attendance_sessions ats JOIN subjects sub ON ats.subject_id=sub.subject_id
          LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id WHERE ats.teacher_id=%s
          GROUP BY sub.subject_id,sub.subject_code,sub.subject_name ORDER BY sub.subject_name""",
            (tid,),
        )
        reports = cursor.fetchall()
        cursor.execute(
            """SELECT DISTINCT st.student_id, st.roll_number, st.full_name
               FROM students st
               JOIN enrollments e ON e.student_id=st.student_id
               JOIN teacher_subject_assignments tsa
                 ON tsa.class_id=e.class_id AND tsa.subject_id=e.subject_id
               WHERE tsa.teacher_id=%s
               ORDER BY st.full_name""",
            (tid,),
        )
        managed_students = cursor.fetchall()
        cursor.execute(
            """SELECT ats.session_date AS report_date, COUNT(ar.attendance_id) AS total_records,
                      COALESCE(SUM(ar.attendance_status IN ('present','late','teacher_approved')),0) AS attended,
                      COALESCE(SUM(ar.attendance_status='absent'),0) AS absent
               FROM attendance_sessions ats LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id
               WHERE ats.teacher_id=%s GROUP BY ats.session_date ORDER BY ats.session_date DESC LIMIT 90""", (tid,)
        )
        daily_reports = cursor.fetchall()
        cursor.execute(
            """SELECT YEAR(ats.session_date) AS report_year,
                      MONTH(ats.session_date) AS report_month_number,
                      COUNT(ar.attendance_id) AS total_records,
                      COALESCE(SUM(ar.attendance_status IN ('present','late','teacher_approved')),0) AS attended,
                      COALESCE(SUM(ar.attendance_status='absent'),0) AS absent
               FROM attendance_sessions ats LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id
               WHERE ats.teacher_id=%s
               GROUP BY YEAR(ats.session_date), MONTH(ats.session_date)
               ORDER BY report_year DESC, report_month_number DESC""", (tid,)
        )
        monthly_reports = cursor.fetchall()
        from calendar import month_abbr
        for row in monthly_reports:
            row["report_month"] = f"{month_abbr[int(row['report_month_number'])]} {int(row['report_year'])}"
        for row in reports:
            row["attendance_rate"] = (
                round(row["present_records"] * 100 / row["total_records"], 2)
                if row["total_records"]
                else 0
            )
        return render_template("teacher/reports.html", reports=reports, managed_students=managed_students, daily_reports=daily_reports, monthly_reports=monthly_reports)
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("teacher_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/session/<int:session_id>/student/<int:student_id>/correct", methods=["POST"])
@login_required("teacher")
def teacher_correct_attendance(session_id, student_id):
    """Teacher correction after session lock; requires a reason and writes audit history."""
    status = request.form.get("attendance_status", "").strip().lower()
    reason = request.form.get("reason", "").strip()
    allowed = {"present", "late", "absent", "teacher_approved", "rejected"}
    if status not in allowed or len(reason) < 8 or len(reason) > 500:
        flash("Choose a valid status and enter a correction reason (8–500 characters).", "danger")
        return redirect(url_for("teacher_live_attendance"))
    db = cursor = None
    try:
        db = db_or_error(); cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """SELECT ats.session_id, ats.session_status
               FROM attendance_sessions ats
               JOIN teacher_subject_assignments tsa ON tsa.teacher_id=ats.teacher_id
                 AND tsa.class_id=ats.class_id AND tsa.subject_id=ats.subject_id
               JOIN enrollments e ON e.class_id=ats.class_id AND e.subject_id=ats.subject_id
               WHERE ats.session_id=%s AND ats.teacher_id=%s AND e.student_id=%s
               LIMIT 1
               FOR UPDATE""", (session_id, tid, student_id)
        )
        session_record = cursor.fetchone()
        if not session_record:
            abort(404)
        if session_record["session_status"] != "completed":
            flash("Attendance can only be corrected after session completion.", "warning")
            return redirect(url_for("teacher_live_attendance"))
        cursor.execute(
            """INSERT INTO attendance_records (session_id,student_id,attendance_status,qr_verified,face_verified)
               VALUES (%s,%s,%s,FALSE,FALSE)
               ON DUPLICATE KEY UPDATE attendance_status=VALUES(attendance_status), marked_at=CURRENT_TIMESTAMP""",
            (session_id, student_id, status)
        )
        write_audit_log(cursor, session["user_id"], "teacher.attendance_corrected", "attendance", f"{session_id}:{student_id}", {"status":status,"reason":reason})
        db.commit(); flash("Attendance correction saved and audit logged.", "success")
    except Exception:
        if db: db.rollback()
        logger.exception("Attendance correction failed session=%s student=%s", session_id, student_id)
        flash("Attendance correction failed.", "danger")
    finally:
        close_db(cursor, db)
    return redirect(url_for("teacher_live_attendance"))


@app.route("/teacher/session/<int:session_id>/complete", methods=["POST"])
@login_required("teacher")
def complete_session(session_id):
    db = cursor = None
    try:
        db = db_or_error()
        # teacher_id_for() expects dictionary rows; using a tuple cursor here
        # previously raised TypeError and made the Complete action unusable.
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """UPDATE attendance_sessions
            SET session_status='completed', end_time=CURTIME()
            WHERE session_id=%s AND teacher_id=%s AND session_status IN ('active','expired')""",
            (session_id, tid),
        )
        if cursor.rowcount != 1:
            db.rollback()
            flash("Session not found or already completed.", "warning")
        else:
            # Finalize the register: every enrolled student without an existing
            # attendance result is marked absent. INSERT IGNORE plus the unique
            # (session_id, student_id) key protects against concurrent QR posts.
            cursor.execute(
                """INSERT IGNORE INTO attendance_records
                (session_id, student_id, attendance_status, qr_verified, face_verified)
                SELECT ats.session_id, e.student_id, 'absent', FALSE, FALSE
                FROM attendance_sessions ats
                JOIN enrollments e ON e.subject_id=ats.subject_id AND e.class_id=ats.class_id
                LEFT JOIN attendance_records ar
                  ON ar.session_id=ats.session_id AND ar.student_id=e.student_id
                WHERE ats.session_id=%s AND ar.attendance_id IS NULL""",
                (session_id,),
            )
            absent_count = max(cursor.rowcount, 0)

            # Notify students who were finalized as absent when this session closed.
            if absent_count:
                cursor.execute(
                    """INSERT INTO notifications
                       (user_id, title, message, notification_type, is_read)
                       SELECT st.user_id,
                              'Attendance marked: Absent',
                              CONCAT('You were marked Absent for attendance session #', ar.session_id,
                                     ' because no attendance was recorded before the session closed.'),
                              'attendance', 0
                       FROM attendance_records ar
                       JOIN students st ON st.student_id=ar.student_id
                       WHERE ar.session_id=%s
                         AND ar.attendance_status='absent'
                         AND st.user_id IS NOT NULL""",
                    (session_id,),
                )

            add_notification(
                cursor,
                session["user_id"],
                "Attendance session completed",
                f"Attendance session #{session_id} is complete. {absent_count} student(s) were marked absent.",
                "attendance",
            )
            db.commit()
            flash(
                f"Session completed. {absent_count} absent record(s) added.", "success"
            )
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable.", "danger")
    except Exception:
        if db:
            db.rollback()
        logger.exception("Could not complete attendance session %s", session_id)
        flash("Session could not be completed. No changes were saved.", "danger")
    finally:
        close_db(cursor, db)
    return redirect(url_for("teacher_live_attendance"))


@app.route("/admin/attendance/backfill")
@login_required("admin")
def admin_attendance_backfill():
    """List completed sessions that have no attendance record for at least one student profile."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        # Do not infer a historical roster from today's enrollments. This count is
        # intentionally based on all student profiles; the admin chooses the
        # historical roster explicitly on the preview page.
        cursor.execute("""SELECT ats.session_id, ats.session_date, ats.start_time,
                sub.subject_name, c.class_name, c.semester, c.section,
                (SELECT COUNT(*) FROM students) AS student_count,
                (SELECT COUNT(*) FROM students s
                    WHERE NOT EXISTS (
                        SELECT 1 FROM attendance_records ar
                        WHERE ar.session_id=ats.session_id AND ar.student_id=s.student_id
                    )) AS missing_count
            FROM attendance_sessions ats
            JOIN subjects sub ON sub.subject_id=ats.subject_id
            JOIN class_sections c ON c.class_id=ats.class_id
            WHERE ats.session_status='completed'
            HAVING missing_count > 0
            ORDER BY ats.session_date DESC, ats.session_id DESC
            LIMIT 200""")
        sessions = cursor.fetchall()
        return render_template("admin/attendance_backfill.html", sessions=sessions)
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("admin_dashboard"))
    except Exception:
        logger.exception("Could not load historical attendance backfill preview")
        flash("Historical attendance preview could not be loaded.", "danger")
        return redirect(url_for("admin_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/admin/attendance/backfill/<int:session_id>", methods=["GET", "POST"])
@login_required("admin")
def admin_attendance_backfill_session(session_id):
    """Backfill only the student IDs explicitly selected by an admin as the historical roster."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)

        if request.method == "POST":
            raw_ids = request.form.getlist("student_ids")
            try:
                selected_ids = sorted(
                    {int(value) for value in raw_ids if value.strip()}
                )
            except (TypeError, ValueError):
                selected_ids = []
            if (
                request.form.get("confirmation", "").strip() != "BACKFILL"
                or request.form.get("roster_confirmed") != "on"
                or not selected_ids
            ):
                flash(
                    "Select the verified historical roster, type BACKFILL and confirm. No records were changed.",
                    "warning",
                )
                return redirect(
                    url_for("admin_attendance_backfill_session", session_id=session_id)
                )

            # Lock the session and validate the selected roster inside the same transaction.
            cursor.execute(
                """SELECT session_id, subject_id, class_id, session_status
                FROM attendance_sessions WHERE session_id=%s FOR UPDATE""",
                (session_id,),
            )
            locked_session = cursor.fetchone()
            if not locked_session or locked_session["session_status"] != "completed":
                db.rollback()
                flash("Only existing completed sessions can be backfilled.", "danger")
                return redirect(url_for("admin_attendance_backfill"))

            placeholders = ",".join(["%s"] * len(selected_ids))
            cursor.execute(
                f"SELECT student_id FROM students WHERE student_id IN ({placeholders})",
                tuple(selected_ids),
            )
            valid_ids = {int(row["student_id"]) for row in cursor.fetchall()}
            if valid_ids != set(selected_ids):
                db.rollback()
                flash(
                    "The selected roster contains an unknown student. No records were changed.",
                    "danger",
                )
                return redirect(
                    url_for("admin_attendance_backfill_session", session_id=session_id)
                )

            # Insert only for explicitly selected roster members. INSERT IGNORE and
            # the unique(session_id, student_id) key preserve every existing record.
            cursor.executemany(
                """INSERT IGNORE INTO attendance_records
                (session_id, student_id, attendance_status, qr_verified, face_verified)
                VALUES (%s, %s, 'absent', FALSE, FALSE)""",
                [(session_id, sid) for sid in selected_ids],
            )
            inserted_count = max(cursor.rowcount, 0)
            write_audit_log(
                cursor,
                actor_user_id=session.get("user_id"),
                event_type="attendance.historical_backfill",
                resource_type="attendance_session",
                resource_id=session_id,
                details={
                    "selected_student_count": len(selected_ids),
                    "inserted_absent_count": inserted_count,
                },
            )
            db.commit()
            logger.warning(
                "Admin user_id=%s manually selected historical roster for session_id=%s selected=%s inserted_absent=%s",
                session.get("user_id"),
                session_id,
                selected_ids,
                inserted_count,
            )
            flash(
                f"Historical backfill complete. {inserted_count} absent record(s) inserted from the {len(selected_ids)} student(s) you selected; existing records were preserved.",
                "success",
            )
            return redirect(url_for("admin_attendance_backfill"))

        cursor.execute(
            """SELECT ats.session_id, ats.subject_id, ats.class_id, ats.session_date,
                ats.start_time, ats.session_status, sub.subject_name,
                c.class_name, c.semester, c.section
            FROM attendance_sessions ats
            JOIN subjects sub ON sub.subject_id=ats.subject_id
            JOIN class_sections c ON c.class_id=ats.class_id
            WHERE ats.session_id=%s""",
            (session_id,),
        )
        attendance_session = cursor.fetchone()
        if (
            not attendance_session
            or attendance_session["session_status"] != "completed"
        ):
            flash("Only existing completed sessions can be previewed.", "warning")
            return redirect(url_for("admin_attendance_backfill"))

        # Display every student profile so former students can be selected too.
        # Current enrollment is shown only as context and is never used to decide
        # who gets marked absent for a historical session.
        cursor.execute(
            """SELECT s.student_id, s.roll_number, s.full_name,
                EXISTS(SELECT 1 FROM enrollments e
                    WHERE e.student_id=s.student_id
                      AND e.subject_id=%s AND e.class_id=%s) AS currently_enrolled,
                ar.attendance_status AS existing_status
            FROM students s
            LEFT JOIN attendance_records ar
              ON ar.session_id=%s AND ar.student_id=s.student_id
            ORDER BY s.roll_number, s.full_name""",
            (
                attendance_session["subject_id"],
                attendance_session["class_id"],
                session_id,
            ),
        )
        roster_students = cursor.fetchall()
        selectable_students = [
            row for row in roster_students if not row["existing_status"]
        ]
        return render_template(
            "admin/attendance_backfill_preview.html",
            attendance_session=attendance_session,
            roster_students=roster_students,
            selectable_count=len(selectable_students),
        )
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable.", "danger")
        return redirect(url_for("admin_dashboard"))
    except Exception:
        if db:
            db.rollback()
        logger.exception(
            "Historical attendance backfill failed for session %s", session_id
        )
        flash("Backfill failed. The transaction was rolled back.", "danger")
        return redirect(url_for("admin_attendance_backfill"))
    finally:
        close_db(cursor, db)


def _fetch_low_attendance_students(cursor, threshold=75.0, limit=20):
    """Read-only attendance watchlist based on enrolled subject/class sessions."""
    cursor.execute(
        """
        SELECT s.student_id, s.roll_number, s.full_name, s.course,
               s.semester, s.section,
               COUNT(DISTINCT ats.session_id) AS total_sessions,
               COUNT(DISTINCT CASE
                   WHEN ar.attendance_status IN ('present', 'late')
                   THEN ats.session_id END) AS attended_sessions
        FROM students s
        JOIN enrollments e ON e.student_id = s.student_id
        JOIN attendance_sessions ats
          ON ats.class_id = e.class_id AND ats.subject_id = e.subject_id
        LEFT JOIN attendance_records ar
          ON ar.session_id = ats.session_id AND ar.student_id = s.student_id
        JOIN users u ON u.user_id = s.user_id AND u.is_active = 1
        GROUP BY s.student_id, s.roll_number, s.full_name, s.course,
                 s.semester, s.section
        HAVING COUNT(DISTINCT ats.session_id) >= 5
           AND (COUNT(DISTINCT CASE
               WHEN ar.attendance_status IN ('present', 'late')
               THEN ats.session_id END) * 100.0
               / COUNT(DISTINCT ats.session_id)) < %s
        ORDER BY (COUNT(DISTINCT CASE
            WHEN ar.attendance_status IN ('present', 'late')
            THEN ats.session_id END) * 100.0
            / COUNT(DISTINCT ats.session_id)) ASC,
            s.full_name ASC
        LIMIT %s
        """,
        (float(threshold), int(limit)),
    )
    rows = cursor.fetchall()
    for row in rows:
        total = int(row.get("total_sessions") or 0)
        attended = int(row.get("attended_sessions") or 0)
        row["attendance_rate"] = round(attended * 100.0 / total, 1) if total else 0.0
        row["missed_sessions"] = max(0, total - attended)
    return rows


@app.route("/admin/reports/low-attendance.csv")
@login_required("admin")
def export_low_attendance_csv():
    """Export the read-only low-attendance watchlist for authorized administrators."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        rows = _fetch_low_attendance_students(cursor, threshold=75.0, limit=10000)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Roll Number", "Student Name", "Course", "Semester", "Section",
            "Total Sessions", "Attended Sessions", "Missed Sessions", "Attendance %",
        ])
        for row in rows:
            # Prefix formula-like values to prevent spreadsheet formula injection.
            values = [
                row.get("roll_number", ""), row.get("full_name", ""),
                row.get("course", ""), row.get("semester", ""),
                row.get("section", ""), row.get("total_sessions", 0),
                row.get("attended_sessions", 0), row.get("missed_sessions", 0),
                row.get("attendance_rate", 0),
            ]
            writer.writerow([
                ("'" + str(value)) if isinstance(value, str) and value.startswith(("=", "+", "-", "@")) else value
                for value in values
            ])
        payload = io.BytesIO(output.getvalue().encode("utf-8-sig"))
        return send_file(
            payload, mimetype="text/csv", as_attachment=True,
            download_name="attendai_low_attendance_report.csv",
        )
    except RuntimeError:
        flash("Database unavailable. Please try again.", "danger")
        return redirect(url_for("admin_dashboard"))
    except Exception:
        logger.exception("Low attendance CSV export failed")
        flash("Low attendance report could not be exported.", "danger")
        return redirect(url_for("admin_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/admin/dashboard")
@login_required("admin")
def admin_dashboard():
    """System-wide operational analytics for administrators."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)

        cursor.execute("SELECT role, COUNT(*) AS total FROM users GROUP BY role")
        counts = {row["role"]: int(row["total"]) for row in cursor.fetchall()}
        for role_name in ("student", "teacher", "admin"):
            counts.setdefault(role_name, 0)

        cursor.execute(
            "SELECT COUNT(*) AS total_users, COALESCE(SUM(is_active=1),0) AS active_users FROM users"
        )
        user_stats = cursor.fetchone() or {"total_users": 0, "active_users": 0}

        cursor.execute("""SELECT COUNT(*) AS total_sessions,
            COALESCE(SUM(session_status='active' AND qr_expires_at>NOW()),0) AS active_sessions,
            COALESCE(SUM(session_date=CURDATE()),0) AS today_sessions
            FROM attendance_sessions""")
        session_stats = cursor.fetchone() or {
            "total_sessions": 0,
            "active_sessions": 0,
            "today_sessions": 0,
        }

        cursor.execute("""SELECT COUNT(*) AS total_records,
            COALESCE(SUM(attendance_status IN ('present','late')),0) AS present_records,
            COALESCE(SUM(attendance_status='absent'),0) AS absent_records,
            COALESCE(SUM(attendance_status='rejected'),0) AS rejected_records,
            COALESCE(SUM(verification_result='suspicious'),0) AS suspicious_records
            FROM attendance_records""")
        attendance_stats = cursor.fetchone() or {}
        total_records = int(attendance_stats.get("total_records") or 0)
        present_records = int(attendance_stats.get("present_records") or 0)
        attendance_rate = (
            round(present_records * 100 / total_records, 1) if total_records else 0.0
        )

        cursor.execute("SELECT CURDATE() AS database_today")
        database_today = cursor.fetchone()["database_today"]
        cursor.execute("""SELECT DATE_FORMAT(ats.session_date, '%a') AS day_label,
            DATE_FORMAT(ats.session_date, '%Y-%m-%d') AS day_key,
            COUNT(ar.attendance_id) AS total_records,
            COALESCE(SUM(ar.attendance_status IN ('present','late')),0) AS present_records
            FROM attendance_sessions ats
            LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id
            WHERE ats.session_date >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
              AND ats.session_date <= CURDATE()
            GROUP BY ats.session_date ORDER BY ats.session_date""")
        trend_rows = cursor.fetchall()
        trend_by_day = {row["day_key"]: row for row in trend_rows}
        trend = []
        for offset in range(6, -1, -1):
            day = database_today - timedelta(days=offset)
            key = day.strftime("%Y-%m-%d")
            row = trend_by_day.get(key, {})
            trend.append(
                {
                    "label": day.strftime("%a"),
                    "total": int(row.get("total_records") or 0),
                    "present": int(row.get("present_records") or 0),
                }
            )

        cursor.execute("""SELECT attendance_status, COUNT(*) AS total
            FROM attendance_records GROUP BY attendance_status""")
        status_rows = cursor.fetchall()
        status_counts = {
            row["attendance_status"]: int(row["total"]) for row in status_rows
        }
        for status in ("present", "late", "absent", "rejected"):
            status_counts.setdefault(status, 0)

        cursor.execute("""SELECT sub.subject_code, sub.subject_name,
            COUNT(ar.attendance_id) AS total_records,
            COALESCE(SUM(ar.attendance_status IN ('present','late')),0) AS present_records
            FROM subjects sub
            JOIN attendance_sessions ats ON ats.subject_id=sub.subject_id
            LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id
            GROUP BY sub.subject_id, sub.subject_code, sub.subject_name
            ORDER BY total_records DESC, sub.subject_name ASC LIMIT 5""")
        subject_rows = cursor.fetchall()
        subjects = []
        for row in subject_rows:
            total = int(row["total_records"] or 0)
            present = int(row["present_records"] or 0)
            subjects.append(
                {
                    "code": row["subject_code"],
                    "name": row["subject_name"],
                    "total": total,
                    "rate": round(present * 100 / total, 1) if total else 0.0,
                }
            )

        cursor.execute("""SELECT ats.session_id, ats.session_date, ats.start_time,
            CASE WHEN ats.session_status='active' AND ats.qr_expires_at<=NOW() THEN 'expired' ELSE ats.session_status END AS session_status,
            sub.subject_name, c.class_name, c.semester, c.section,
            t.full_name AS teacher_name, COUNT(ar.attendance_id) AS marked_count
            FROM attendance_sessions ats
            JOIN subjects sub ON sub.subject_id=ats.subject_id
            JOIN class_sections c ON c.class_id=ats.class_id
            JOIN teachers t ON t.teacher_id=ats.teacher_id
            LEFT JOIN attendance_records ar ON ar.session_id=ats.session_id
            GROUP BY ats.session_id, ats.session_date, ats.start_time, ats.session_status, ats.qr_expires_at,
                sub.subject_name, c.class_name, c.semester, c.section, t.full_name
            ORDER BY ats.session_id DESC LIMIT 6""")
        recent_sessions = cursor.fetchall()
        for item in recent_sessions:
            if item.get("session_date"):
                item["session_date_label"] = item["session_date"].strftime("%d %b %Y")
            if item.get("start_time"):
                item["start_time_label"] = str(item["start_time"])

        low_attendance_students = _fetch_low_attendance_students(cursor, threshold=75.0, limit=10)

        return render_template(
            "admin/dashboard.html",
            counts=counts,
            user_stats=user_stats,
            session_stats=session_stats,
            attendance_stats=attendance_stats,
            attendance_rate=attendance_rate,
            trend=trend,
            status_counts=status_counts,
            subjects=subjects,
            recent_sessions=recent_sessions,
            low_attendance_students=low_attendance_students,
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("login"))
    except Exception:
        logger.exception("Admin dashboard analytics failed")
        flash("Dashboard analytics could not be loaded. Please try again.", "danger")
        return redirect(url_for("login"))
    finally:
        close_db(cursor, db)


@app.route("/admin/academic-management")
@login_required("admin")
def admin_academic_management():
    """Admin interface for managing core academic records through the JSON API."""
    return render_template("admin/academic_management.html")


@app.route("/admin/users", methods=["GET"])
@login_required("admin")
def admin_users():
    """Show the admin user directory with safe server-side search and filters."""
    db = cursor = None
    search = request.args.get("q", "").strip()[:100]
    role_filter = request.args.get("role", "all").strip().lower()
    status_filter = request.args.get("status", "all").strip().lower()

    allowed_roles = {"all", "student", "teacher", "admin"}
    allowed_statuses = {"all", "active", "inactive"}
    if role_filter not in allowed_roles:
        role_filter = "all"
    if status_filter not in allowed_statuses:
        status_filter = "all"

    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        conditions = []
        params = []

        if search:
            conditions.append("(CAST(user_id AS CHAR) LIKE %s OR username LIKE %s OR email LIKE %s)")
            pattern = f"%{search}%"
            params.extend([pattern, pattern, pattern])
        if role_filter != "all":
            conditions.append("role = %s")
            params.append(role_filter)
        if status_filter != "all":
            conditions.append("is_active = %s")
            params.append(1 if status_filter == "active" else 0)

        where_clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        cursor.execute(
            "SELECT user_id,username,email,role,is_active,created_at "
            "FROM users" + where_clause + " ORDER BY user_id DESC LIMIT 500",
            tuple(params),
        )
        users = cursor.fetchall()
        return render_template(
            "admin/users.html",
            users=users,
            search=search,
            role_filter=role_filter,
            status_filter=status_filter,
            result_count=len(users),
        )
    except RuntimeError:
        flash("Database unavailable.", "danger")
        return redirect(url_for("admin_dashboard"))
    finally:
        close_db(cursor, db)


@app.route("/admin/teachers/template")
@login_required("admin")
def admin_teacher_template():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Teachers"
    ws.append(
        [
            "employee_id",
            "teacher_name",
            "email",
            "department",
            "subject_code",
            "subject_name",
            "class_name",
            "semester",
            "section",
            "academic_year",
        ]
    )
    ws.append(
        [
            "TCH001",
            "Example Teacher",
            "teacher@example.edu",
            "Computer Science",
            "CS101",
            "Programming",
            "BCA AI & DS",
            5,
            "A",
            "2026-27",
        ]
    )
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name="AttendAI_Teachers_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/admin/teachers/import", methods=["POST"])
@login_required("admin")
def admin_import_teachers():
    upload = request.files.get("excel_file")
    if not upload or not upload.filename.lower().endswith(".xlsx"):
        flash("Please upload a valid .xlsx teacher roster.", "danger")
        return redirect(url_for("admin_users"))
    try:
        rows = read_excel_rows(upload)
        valid_rows, errors = validate_teacher_rows(rows)
        if errors:
            return render_template(
                "admin/import_result.html",
                title="Teacher import validation",
                errors=errors,
                imported=0,
                credentials=[],
            )
        db = cursor = None
        credentials = []
        created = 0
        assignments = 0
        try:
            db = db_or_error()
            cursor = db.cursor(dictionary=True)
            for item in valid_rows:
                cursor.execute(
                    "SELECT teacher_id,user_id FROM teachers WHERE employee_id=%s",
                    (item["employee_id"],),
                )
                teacher = cursor.fetchone()
                if teacher:
                    tid = teacher["teacher_id"]
                    cursor.execute(
                        "SELECT u.email FROM users u WHERE u.user_id=%s",
                        (teacher["user_id"],),
                    )
                    linked = cursor.fetchone()
                    if not linked or linked["email"].lower() != item["email"]:
                        raise ValueError(
                            f"Employee ID {item['employee_id']} is already linked to a different email."
                        )
                else:
                    # If an administrator already created a teacher login, attach
                    # the profile only when the email matches and the account is
                    # explicitly a teacher with no existing teacher profile.
                    cursor.execute(
                        "SELECT user_id,username,role FROM users WHERE email=%s",
                        (item["email"],),
                    )
                    existing = cursor.fetchone()
                    if existing:
                        if existing["role"] != "teacher":
                            raise ValueError(
                                f"Email belongs to a non-teacher account: {item['email']}"
                            )
                        cursor.execute(
                            "SELECT teacher_id FROM teachers WHERE user_id=%s",
                            (existing["user_id"],),
                        )
                        if cursor.fetchone():
                            raise ValueError(
                                f"Teacher account is already linked to another employee ID: {item['email']}"
                            )
                        uid = existing["user_id"]
                        cursor.execute(
                            "INSERT INTO teachers(user_id,employee_id,full_name,department) VALUES(%s,%s,%s,%s)",
                            (
                                uid,
                                item["employee_id"],
                                item["teacher_name"],
                                item["department"],
                            ),
                        )
                        tid = cursor.lastrowid
                        created += 1
                    else:
                        username = re.sub(r"[^A-Za-z0-9_.-]", "", item["employee_id"])[
                            :50
                        ]
                        cursor.execute(
                            "SELECT user_id FROM users WHERE username=%s", (username,)
                        )
                        if cursor.fetchone():
                            raise ValueError(
                                f"Username already exists for employee ID: {item['employee_id']}"
                            )
                        password = secrets.token_urlsafe(12)
                        cursor.execute(
                            "INSERT INTO users(username,email,password_hash,role,must_change_password) VALUES(%s,%s,%s,'teacher',TRUE)",
                            (username, item["email"], generate_password_hash(password)),
                        )
                        uid = cursor.lastrowid
                        cursor.execute(
                            "INSERT INTO teachers(user_id,employee_id,full_name,department) VALUES(%s,%s,%s,%s)",
                            (
                                uid,
                                item["employee_id"],
                                item["teacher_name"],
                                item["department"],
                            ),
                        )
                        tid = cursor.lastrowid
                        created += 1
                        credentials.append(
                            {
                                "username": username,
                                "email": item["email"],
                                "temporary_password": password,
                            }
                        )
                cursor.execute(
                    "INSERT INTO subjects(subject_code,subject_name) VALUES(%s,%s) ON DUPLICATE KEY UPDATE subject_name=VALUES(subject_name)",
                    (item["subject_code"], item["subject_name"]),
                )
                cursor.execute(
                    "SELECT subject_id FROM subjects WHERE subject_code=%s",
                    (item["subject_code"],),
                )
                sid = cursor.fetchone()["subject_id"]
                cursor.execute(
                    """INSERT INTO class_sections(class_name,semester,section,academic_year)
                                  VALUES(%s,%s,%s,%s)
                                  ON DUPLICATE KEY UPDATE class_id=LAST_INSERT_ID(class_id)""",
                    (
                        item["class_name"],
                        item["semester"],
                        item["section"],
                        item["academic_year"],
                    ),
                )
                cid = cursor.lastrowid
                if not cid:
                    cursor.execute(
                        """SELECT class_id FROM class_sections WHERE class_name=%s AND semester=%s
                                      AND section=%s AND academic_year=%s""",
                        (
                            item["class_name"],
                            item["semester"],
                            item["section"],
                            item["academic_year"],
                        ),
                    )
                    cid = cursor.fetchone()["class_id"]
                cursor.execute(
                    """INSERT IGNORE INTO teacher_subject_assignments(teacher_id,subject_id,class_id)
                                  VALUES(%s,%s,%s)""",
                    (tid, sid, cid),
                )
                assignments += cursor.rowcount
            db.commit()
        except Exception:
            if db:
                db.rollback()
            raise
        finally:
            close_db(cursor, db)
        return render_template(
            "admin/import_result.html",
            title="Teacher import complete",
            errors=[],
            imported=created,
            assignments=assignments,
            credentials=credentials,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin_users"))
    except Exception:
        logger.exception("Teacher roster import failed")
        flash("Teacher import failed. No changes were saved.", "danger")
        return redirect(url_for("admin_users"))


def _issue_temporary_password(cursor, user_id):
    """Set a one-time temporary password; never expose or retrieve stored hashes."""
    temporary_password = secrets.token_urlsafe(12)
    cursor.execute(
        "UPDATE users SET password_hash=%s, must_change_password=TRUE WHERE user_id=%s AND is_active=TRUE",
        (generate_password_hash(temporary_password), user_id),
    )
    if cursor.rowcount != 1:
        raise ValueError("Active account not found.")
    return temporary_password


@app.route("/admin/users/<int:user_id>/reset-password", methods=["POST"])
@login_required("admin")
def admin_reset_user_password(user_id):
    """Admin can issue a one-time temporary password for any active non-self account."""
    if user_id == session.get("user_id"):
        flash("Use Change Password to update your own password.", "warning")
        return redirect(url_for("admin_users"))
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        cursor.execute("SELECT user_id,role,is_active FROM users WHERE user_id=%s", (user_id,))
        target = cursor.fetchone()
        if not target or not target["is_active"]:
            flash("Active user account not found.", "warning")
            return redirect(url_for("admin_users"))
        temporary_password = _issue_temporary_password(cursor, user_id)
        write_audit_log(cursor, session["user_id"], "admin.password_reset",
                        "user", user_id, {"target_role": target["role"]})
        db.commit()
        return render_template("admin/password_reset_result.html",
                               username=str(user_id), temporary_password=temporary_password,
                               back_url=url_for("admin_users"))
    except Exception:
        if db: db.rollback()
        logger.exception("Admin password reset failed")
        flash("Password reset failed. No change was saved.", "danger")
        return redirect(url_for("admin_users"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/students/<int:student_id>/reset-password", methods=["POST"])
@login_required("teacher")
def teacher_reset_student_password(student_id):
    """Teacher may reset only students enrolled in a class/subject taught by them."""
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """SELECT st.user_id, st.full_name
               FROM students st
               JOIN enrollments e ON e.student_id=st.student_id
               JOIN teacher_subject_assignments tsa
                 ON tsa.class_id=e.class_id AND tsa.subject_id=e.subject_id
               WHERE st.student_id=%s AND tsa.teacher_id=%s
               LIMIT 1""",
            (student_id, tid),
        )
        target = cursor.fetchone()
        if not target:
            abort(403)
        temporary_password = _issue_temporary_password(cursor, target["user_id"])
        write_audit_log(cursor, session["user_id"], "teacher.student_password_reset",
                        "student", student_id, {})
        db.commit()
        return render_template("admin/password_reset_result.html",
                               username=target["full_name"], temporary_password=temporary_password,
                               back_url=url_for("teacher_reports"))
    except Exception:
        if db: db.rollback()
        logger.exception("Teacher student password reset failed")
        flash("Password reset failed. Check that this student belongs to your assigned class.", "danger")
        return redirect(url_for("teacher_reports"))
    finally:
        close_db(cursor, db)


@app.route("/teacher/reports/export.xlsx")
@login_required("teacher")
def teacher_reports_export():
    """Export polished monthly, student-wise attendance registers grouped by class and subject."""
    from calendar import month_abbr, month_name, monthrange
    from collections import defaultdict
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor(dictionary=True)
        tid = teacher_id_for(session["user_id"], cursor)
        cursor.execute(
            """SELECT ats.class_id, ats.subject_id, ats.session_date,
                      c.class_name, c.semester, c.section,
                      sub.subject_code, sub.subject_name,
                      st.student_id, st.roll_number, st.full_name,
                      ar.attendance_status, ar.marked_at
               FROM attendance_sessions ats
               JOIN class_sections c ON c.class_id=ats.class_id
               JOIN subjects sub ON sub.subject_id=ats.subject_id
               JOIN enrollments e ON e.class_id=ats.class_id AND e.subject_id=ats.subject_id
               JOIN students st ON st.student_id=e.student_id
               LEFT JOIN attendance_records ar
                 ON ar.session_id=ats.session_id AND ar.student_id=st.student_id
               WHERE ats.teacher_id=%s
               ORDER BY ats.session_date, c.class_name, c.semester, c.section,
                        sub.subject_code, st.roll_number, ar.marked_at""",
            (tid,),
        )
        rows = cursor.fetchall()
        if not rows:
            flash("No attendance sessions available to export yet.", "info")
            return redirect(url_for("teacher_reports"))

        # One worksheet per class + subject + month. Missing records stay blank.
        groups = defaultdict(lambda: {"students": {}, "statuses": {}})
        for row in rows:
            session_date = row["session_date"]
            if hasattr(session_date, "date"):
                session_date = session_date.date()
            month_key = (row["class_id"], row["subject_id"], session_date.year, session_date.month)
            group = groups[month_key]
            student_id = row["student_id"]
            group["students"][student_id] = {"roll": row["roll_number"], "name": row["full_name"]}
            raw_status = (row.get("attendance_status") or "").lower()
            if raw_status:
                code = {
                    "present": "P", "teacher_approved": "P", "late": "L",
                    "absent": "A", "rejected": "R",
                }.get(raw_status)
                if code:
                    # The register has one cell per calendar day. If multiple sessions
                    # exist that day, keep the strongest attendance outcome: attended
                    # (P) over late (L), then absent (A), then rejected (R).
                    key = (student_id, session_date.day)
                    priority = {"R": 0, "A": 1, "L": 2, "P": 3}
                    previous = group["statuses"].get(key)
                    if previous is None or priority[code] > priority[previous]:
                        group["statuses"][key] = code
            group["meta"] = row

        wb = Workbook()
        wb.remove(wb.active)
        colors = {"P": "A7E8B2", "L": "A9D7FF", "A": "FFB3B3", "R": "D9DDE5"}
        navy, navy_light, teal = "17365D", "24476F", "0F766E"
        white, text_dark, muted, pale = "FFFFFF", "203047", "64748B", "F3F7FC"
        thin = Side(style="thin", color="DCE5F0")
        medium = Side(style="medium", color=navy)

        for (class_id, subject_id, year, month), group in sorted(groups.items()):
            meta = group["meta"]
            days = monthrange(year, month)[1]
            month_label = f"{month_name[month]} {year}"
            raw_title = f"{meta['subject_code']}_{meta['class_name']}_S{meta['semester']}_{meta['section']}_{year}-{month:02d}"
            sheet_title = "".join(ch if ch not in '[]:*?/\\' else "_" for ch in raw_title)[:31]
            base_title, suffix = sheet_title, 1
            while sheet_title in wb.sheetnames:
                tail = f"_{suffix}"
                sheet_title = base_title[:31-len(tail)] + tail
                suffix += 1

            ws = wb.create_sheet(sheet_title)
            last_col = days + 3
            last_letter = get_column_letter(last_col)
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
            title = ws.cell(1, 1, "AttendAI  |  MONTHLY ATTENDANCE REGISTER")
            title.fill = PatternFill("solid", fgColor=navy)
            title.font = Font(name="Aptos Display", size=16, bold=True, color=white)
            title.alignment = Alignment(horizontal="left", vertical="center")
            ws.row_dimensions[1].height = 32

            ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last_col)
            subtitle = ws.cell(2, 1,
                f"{meta['subject_code']} — {meta['subject_name']}   •   {meta['class_name']}   •   "
                f"Semester {meta['semester']} / Section {meta['section']}   •   {month_label}")
            subtitle.fill = PatternFill("solid", fgColor="EAF1F8")
            subtitle.font = Font(name="Aptos", size=10, bold=True, color=navy_light)
            subtitle.alignment = Alignment(horizontal="left", vertical="center")
            ws.row_dimensions[2].height = 24

            headers = ["Roll Number", "Student Name"] + [
                f"{day:02d}-{month_abbr[month]}" for day in range(1, days + 1)
            ] + ["Attendance %"]
            for col_idx, label in enumerate(headers, start=1):
                cell = ws.cell(3, col_idx, label)
                cell.fill = PatternFill("solid", fgColor=navy if col_idx <= 2 else navy_light)
                cell.font = Font(name="Aptos", size=9, bold=True, color=white)
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = Border(left=thin, right=thin, top=thin, bottom=medium)
            ws.row_dimensions[3].height = 26

            ordered_students = sorted(group["students"].items(),
                key=lambda item: (str(item[1]["roll"]).casefold(), str(item[1]["name"]).casefold()))
            for student_id, student in ordered_students:
                student_codes = [group["statuses"].get((student_id, day), "") for day in range(1, days + 1)]
                counted = [code for code in student_codes if code in {"P", "L", "A"}]
                attended = sum(code in {"P", "L"} for code in counted)
                attendance_pct = attended / len(counted) if counted else None
                ws.append([student["roll"], student["name"]] + student_codes + [attendance_pct])
                row_num = ws.max_row
                base_fill = white if row_num % 2 == 0 else pale
                for col_idx in range(1, last_col + 1):
                    cell = ws.cell(row_num, col_idx)
                    cell.fill = PatternFill("solid", fgColor=base_fill)
                    cell.font = Font(name="Aptos", size=10, color=text_dark)
                    cell.alignment = Alignment(horizontal="left" if col_idx <= 2 else "center", vertical="center")
                    cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
                for day, code in enumerate(student_codes, start=1):
                    if code:
                        cell = ws.cell(row_num, day + 2)
                        cell.fill = PatternFill("solid", fgColor=colors[code])
                        cell.font = Font(name="Aptos", size=10, bold=True, color=text_dark)
                pct_cell = ws.cell(row_num, last_col)
                pct_cell.number_format = "0.00%"
                pct_cell.font = Font(name="Aptos", size=10, bold=True, color=teal if attendance_pct is not None else muted)
                pct_cell.fill = PatternFill("solid", fgColor="E5F4F1" if attendance_pct is not None else base_fill)
                pct_cell.alignment = Alignment(horizontal="center", vertical="center")
                ws.row_dimensions[row_num].height = 21

            ws.freeze_panes = None  # Keep the register visually continuous; no freeze-pane divider.
            ws.column_dimensions["A"].width = 17
            ws.column_dimensions["B"].width = 27
            for col in range(3, days + 3):
                ws.column_dimensions[get_column_letter(col)].width = 10
            ws.column_dimensions[last_letter].width = 16
            ws.sheet_view.showGridLines = False
            ws.sheet_view.zoomScale = 90
            ws.sheet_properties.tabColor = teal
            ws.sheet_properties.pageSetUpPr.fitToPage = True
            ws.page_setup.fitToWidth = 1
            ws.page_setup.fitToHeight = 0
            ws.page_setup.orientation = "landscape"
            ws.print_title_rows = "1:3"
            ws.print_options.horizontalCentered = True
            ws.page_margins.left = ws.page_margins.right = 0.25
            ws.page_margins.top = ws.page_margins.bottom = 0.5

        legend = wb.create_sheet("Legend")
        legend.sheet_properties.tabColor = "D69E2E"
        legend.merge_cells("A1:C1")
        legend["A1"] = "AttendAI  |  ATTENDANCE LEGEND"
        legend["A1"].fill = PatternFill("solid", fgColor=navy)
        legend["A1"].font = Font(name="Aptos Display", size=15, bold=True, color=white)
        legend["A1"].alignment = Alignment(vertical="center")
        legend.row_dimensions[1].height = 32
        for col, label in enumerate(["Code", "Meaning", "Colour"], start=1):
            cell = legend.cell(3, col, label)
            cell.fill = PatternFill("solid", fgColor=navy_light)
            cell.font = Font(name="Aptos", bold=True, color=white)
            cell.alignment = Alignment(horizontal="center")
        legend_rows = [("P", "Present / Teacher Approved", "Green"), ("L", "Late", "Blue"),
                       ("A", "Absent", "Red"), ("R", "Rejected", "Grey"),
                       ("Blank", "No attendance record", "No fill")]
        for code, meaning, color_name in legend_rows:
            legend.append([code, meaning, color_name])
            row_num = legend.max_row
            for cell in legend[row_num]:
                cell.font = Font(name="Aptos", size=11, color=text_dark)
                cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
                cell.alignment = Alignment(vertical="center")
            if code in colors:
                legend.cell(row_num, 1).fill = PatternFill("solid", fgColor=colors[code])
                legend.cell(row_num, 1).font = Font(name="Aptos", size=11, bold=True, color=text_dark)
        legend.column_dimensions["A"].width = 16
        legend.column_dimensions["B"].width = 34
        legend.column_dimensions["C"].width = 18
        legend.sheet_view.showGridLines = False
        legend.freeze_panes = "A4"

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return send_file(output, as_attachment=True,
            download_name="AttendAI_Monthly_Attendance_Register.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except Exception:
        logger.exception("Monthly attendance Excel export failed")
        flash("Attendance Excel export failed.", "danger")
        return redirect(url_for("teacher_reports"))
    finally:
        close_db(cursor, db)


@app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@login_required("admin")
def admin_toggle_user(user_id):
    if user_id == session["user_id"]:
        flash("You cannot deactivate your own account.", "warning")
        return redirect(url_for("admin_users"))
    db = cursor = None
    try:
        db = db_or_error()
        cursor = db.cursor()
        cursor.execute(
            "UPDATE users SET is_active=NOT is_active WHERE user_id=%s", (user_id,)
        )
        db.commit()
        flash(
            "Account status updated." if cursor.rowcount else "User not found.",
            "success" if cursor.rowcount else "warning",
        )
    except RuntimeError:
        if db:
            db.rollback()
        flash("Database unavailable.", "danger")
    finally:
        close_db(cursor, db)
    return redirect(url_for("admin_users"))


@app.route("/admin/settings")
@login_required("admin")
def admin_settings():
    return render_template("admin/settings.html")


@app.errorhandler(400)
def bad_request(error):
    return (
        render_template(
            "errors/400.html", message=getattr(error, "description", "Invalid request.")
        ),
        400,
    )


@app.errorhandler(403)
def forbidden(error):
    return render_template("errors/403.html"), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("errors/404.html"), 404


@app.errorhandler(500)
def internal_error(error):
    logger.exception("Unhandled application error")
    return render_template("errors/500.html"), 500


if __name__ == "__main__":
    app.run(host=Config.APP_HOST, port=Config.APP_PORT, debug=False)
