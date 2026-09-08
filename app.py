from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash
from modules.database import get_db_connection

app = Flask(__name__)

app.config["SECRET_KEY"] = "attendai-development-key"


@app.route("/")
def home():
    return redirect(url_for("login"))


@app.route("/db-test")
def db_test():
    db = get_db_connection()

    if db:
        db.close()
        return "Database connection successful!"

    return "Database connection failed!", 500


@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Email and password are required.")
            return redirect(url_for("login"))

        db = get_db_connection()

        if not db:
            flash("Database connection failed.")
            return redirect(url_for("login"))

        cursor = db.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT user_id, email, password_hash, role, is_active
                FROM users
                WHERE email = %s
                """,
                (email,)
            )

            user = cursor.fetchone()

            if user is None:
                flash("Invalid email or password.")
                return redirect(url_for("login"))

            if not user["is_active"]:
                flash("Your account is inactive.")
                return redirect(url_for("login"))

            if not check_password_hash(user["password_hash"], password):
                flash("Invalid email or password.")
                return redirect(url_for("login"))

            session["user_id"] = user["user_id"]
            session["email"] = user["email"]
            session["role"] = user["role"]

            # Role-based redirect
            if user["role"] == "student":
                return redirect(url_for("student_dashboard"))

            elif user["role"] == "teacher":
                return redirect(url_for("teacher_dashboard"))

            elif user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            flash("Invalid user role.")
            return redirect(url_for("login"))

        finally:
            cursor.close()
            db.close()

    return render_template("login.html")


# =========================
# Student Routes
# =========================

@app.route("/student/dashboard")
def student_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.")
        return redirect(url_for("login"))

    db = get_db_connection()

    student = None
    attendance_percentage = None
    present_count = None
    absent_count = None
    risk_score = None
    ai_insights = []

    if db:
        cursor = db.cursor(dictionary=True)

        try:
            cursor.execute(
                """
                SELECT student_id, roll_number, full_name, course, semester, section
                FROM students
                WHERE user_id = %s
                """,
                (session["user_id"],)
            )

            student = cursor.fetchone()

            if student:
                student_id = student["student_id"]

                cursor.execute(
                    """
                    SELECT
                        COUNT(*) AS total_classes,
                        SUM(
                            CASE
                                WHEN attendance_status IN ('present', 'late')
                                THEN 1 ELSE 0
                            END
                        ) AS present_count,
                        SUM(
                            CASE
                                WHEN attendance_status = 'absent'
                                THEN 1 ELSE 0
                            END
                        ) AS absent_count
                    FROM attendance_records
                    WHERE student_id = %s
                    """,
                    (student_id,)
                )

                attendance_data = cursor.fetchone()

                total_classes = attendance_data["total_classes"] or 0
                present_count = attendance_data["present_count"] or 0
                absent_count = attendance_data["absent_count"] or 0

                if total_classes > 0:
                    attendance_percentage = round(
                        (present_count / total_classes) * 100, 2
                    )

                # Get latest ML risk score if available
                cursor.execute(
                    """
                    SELECT prediction_value
                    FROM ml_predictions
                    WHERE student_id = %s
                      AND prediction_type = 'risk_score'
                    ORDER BY generated_at DESC
                    LIMIT 1
                    """,
                    (student_id,)
                )

                risk_data = cursor.fetchone()

                if risk_data:
                    risk_score = risk_data["prediction_value"]

        finally:
            cursor.close()
            db.close()

    return render_template(
        "student/dashboard.html",
        student=student,
        attendance_percentage=attendance_percentage,
        present_count=present_count,
        absent_count=absent_count,
        risk_score=risk_score,
        ai_insights=ai_insights
    )


@app.route("/student/attendance")
def student_attendance():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.")
        return redirect(url_for("login"))

    db = get_db_connection()

    if not db:
        flash("Database connection failed.")
        return redirect(url_for("student_dashboard"))

    cursor = db.cursor(dictionary=True)

    attendance_percentage = None
    present_count = 0
    absent_count = 0
    subject_attendance = []
    recent_attendance = []

    try:
        # Find the logged-in student
        cursor.execute(
            """
            SELECT student_id
            FROM students
            WHERE user_id = %s
            """,
            (session["user_id"],)
        )

        student = cursor.fetchone()

        if not student:
            flash("Student profile not found.")
            return redirect(url_for("student_dashboard"))

        student_id = student["student_id"]

        # Overall attendance
        cursor.execute(
            """
            SELECT
                COUNT(*) AS total_classes,
                COALESCE(
                    SUM(
                        CASE
                            WHEN attendance_status IN ('present', 'late')
                            THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS present_count,
                COALESCE(
                    SUM(
                        CASE
                            WHEN attendance_status = 'absent'
                            THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS absent_count
            FROM attendance_records
            WHERE student_id = %s
            """,
            (student_id,)
        )

        overall = cursor.fetchone()

        total_classes = overall["total_classes"] or 0
        present_count = overall["present_count"] or 0
        absent_count = overall["absent_count"] or 0

        if total_classes > 0:
            attendance_percentage = round(
                (present_count / total_classes) * 100,
                2
            )

        # Subject-wise attendance
        cursor.execute(
            """
            SELECT
                sub.subject_code,
                sub.subject_name,

                COUNT(ar.attendance_id) AS total_classes,

                COALESCE(
                    SUM(
                        CASE
                            WHEN ar.attendance_status IN ('present', 'late')
                            THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS present_count,

                COALESCE(
                    SUM(
                        CASE
                            WHEN ar.attendance_status = 'absent'
                            THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS absent_count

            FROM attendance_records ar

            JOIN attendance_sessions ats
                ON ar.session_id = ats.session_id

            JOIN subjects sub
                ON ats.subject_id = sub.subject_id

            WHERE ar.student_id = %s

            GROUP BY
                sub.subject_id,
                sub.subject_code,
                sub.subject_name

            ORDER BY sub.subject_name
            """,
            (student_id,)
        )

        subject_rows = cursor.fetchall()

        for subject in subject_rows:

            total = subject["total_classes"] or 0
            present = subject["present_count"] or 0

            if total > 0:
                percentage = round((present / total) * 100, 2)
            else:
                percentage = 0

            subject["attendance_percentage"] = percentage

            subject_attendance.append(subject)

        # Recent attendance
        cursor.execute(
            """
            SELECT
                ats.session_date,
                sub.subject_name,
                ar.attendance_status,
                ar.verification_result

            FROM attendance_records ar

            JOIN attendance_sessions ats
                ON ar.session_id = ats.session_id

            JOIN subjects sub
                ON ats.subject_id = sub.subject_id

            WHERE ar.student_id = %s

            ORDER BY ar.marked_at DESC

            LIMIT 10
            """,
            (student_id,)
        )

        recent_attendance = cursor.fetchall()

    finally:
        cursor.close()
        db.close()

    return render_template(
        "student/attendance.html",
        attendance_percentage=attendance_percentage,
        present_count=present_count,
        absent_count=absent_count,
        subject_attendance=subject_attendance,
        recent_attendance=recent_attendance
    )


@app.route("/student/profile")
def student_profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "student":
        flash("Access denied.")
        return redirect(url_for("login"))

    db = get_db_connection()

    if not db:
        flash("Database connection failed.")
        return redirect(url_for("student_dashboard"))

    cursor = db.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT
                s.student_id,
                s.roll_number,
                s.full_name,
                s.course,
                s.semester,
                s.section,
                u.email
            FROM students s
            JOIN users u ON s.user_id = u.user_id
            WHERE s.user_id = %s
            """,
            (session["user_id"],)
        )

        student = cursor.fetchone()

    finally:
        cursor.close()
        db.close()

    if not student:
        flash("Student profile not found.")
        return redirect(url_for("student_dashboard"))

    return render_template(
        "student/profile.html",
        student=student
    )

# =========================
# Teacher Feature Routes
# =========================

@app.route("/teacher/qr")
def teacher_qr():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "teacher":
        flash("Access denied.")
        return redirect(url_for("login"))

    return render_template("teacher/qr.html")


@app.route("/teacher/live-attendance")
def teacher_live_attendance():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "teacher":
        flash("Access denied.")
        return redirect(url_for("login"))

    return render_template("teacher/live_attendance.html")


@app.route("/teacher/reports")
def teacher_reports():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "teacher":
        flash("Access denied.")
        return redirect(url_for("login"))

    return render_template("teacher/reports.html")

# =========================
# Teacher Dashboard
# =========================

@app.route("/teacher/dashboard")
def teacher_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "teacher":
        flash("Access denied.")
        return redirect(url_for("login"))

    db = get_db_connection()

    if not db:
        flash("Database connection failed.")
        return redirect(url_for("login"))

    cursor = db.cursor(dictionary=True)

    teacher = None
    total_students = 0
    active_classes = 0
    todays_sessions = 0
    attendance_rate = None
    recent_sessions = []
    ai_alerts = []

    try:

        # Get teacher profile
        cursor.execute(
            """
            SELECT
                teacher_id,
                employee_id,
                full_name,
                department
            FROM teachers
            WHERE user_id = %s
            """,
            (session["user_id"],)
        )

        teacher = cursor.fetchone()

        if not teacher:
            flash("Teacher profile not found.")
            return redirect(url_for("login"))

        teacher_id = teacher["teacher_id"]


        # Total students
        cursor.execute(
            """
            SELECT COUNT(DISTINCT student_id) AS total_students
            FROM enrollments
            """
        )

        result = cursor.fetchone()
        total_students = result["total_students"] or 0


        # Active sessions
        cursor.execute(
            """
            SELECT COUNT(*) AS active_classes
            FROM attendance_sessions
            WHERE teacher_id = %s
              AND session_status = 'active'
            """,
            (teacher_id,)
        )

        result = cursor.fetchone()
        active_classes = result["active_classes"] or 0


        # Today's sessions
        cursor.execute(
            """
            SELECT COUNT(*) AS todays_sessions
            FROM attendance_sessions
            WHERE teacher_id = %s
              AND session_date = CURDATE()
            """,
            (teacher_id,)
        )

        result = cursor.fetchone()
        todays_sessions = result["todays_sessions"] or 0


        # Attendance rate
        cursor.execute(
            """
            SELECT
                COUNT(ar.attendance_id) AS total_records,

                COALESCE(
                    SUM(
                        CASE
                            WHEN ar.attendance_status IN ('present', 'late')
                            THEN 1
                            ELSE 0
                        END
                    ),
                    0
                ) AS present_records

            FROM attendance_records ar

            JOIN attendance_sessions ats
                ON ar.session_id = ats.session_id

            WHERE ats.teacher_id = %s
            """,
            (teacher_id,)
        )

        attendance_data = cursor.fetchone()

        total_records = attendance_data["total_records"] or 0
        present_records = attendance_data["present_records"] or 0

        if total_records > 0:
            attendance_rate = round(
                (present_records / total_records) * 100,
                2
            )


        # Recent sessions
        cursor.execute(
            """
            SELECT
                ats.session_date,
                ats.start_time,
                ats.session_status,
                sub.subject_name

            FROM attendance_sessions ats

            JOIN subjects sub
                ON ats.subject_id = sub.subject_id

            WHERE ats.teacher_id = %s

            ORDER BY
                ats.session_date DESC,
                ats.start_time DESC

            LIMIT 10
            """,
            (teacher_id,)
        )

        recent_sessions = cursor.fetchall()


    finally:
        cursor.close()
        db.close()


    return render_template(
        "teacher/dashboard.html",
        teacher=teacher,
        total_students=total_students,
        active_classes=active_classes,
        todays_sessions=todays_sessions,
        attendance_rate=attendance_rate,
        recent_sessions=recent_sessions,
        ai_alerts=ai_alerts
    )


# =========================
# Admin Routes
# =========================

@app.route("/admin/dashboard")
def admin_dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("role") != "admin":
        flash("Access denied.")
        return redirect(url_for("login"))

    return render_template("admin/dashboard.html")


# =========================
# Logout
# =========================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)