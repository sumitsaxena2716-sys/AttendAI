"""Admin-only CRUD API for core AttendAI academic records.

All writes use parameterized SQL and explicit transactions. Existing records are
never hard-deleted by this API; account deactivation is handled separately.
"""
from flask import Blueprint, abort, jsonify, request, session
import secrets
from werkzeug.security import generate_password_hash
import re

from modules.database import get_db_connection
from modules.security import write_audit_log

admin_api = Blueprint("admin_api", __name__, url_prefix="/api/admin")

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, description="A JSON object is required.")
    return data


def _required(data, key, max_len=100):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
        abort(400, description=f"'{key}' is required and must be at most {max_len} characters.")
    return value.strip()


def _positive_int(data, key, required=True):
    value = data.get(key)
    if value in (None, "") and not required:
        return None
    try:
        value = int(value)
    except (TypeError, ValueError):
        abort(400, description=f"'{key}' must be a positive integer.")
    if value <= 0:
        abort(400, description=f"'{key}' must be a positive integer.")
    return value


def _db():
    db = get_db_connection()
    if db is None:
        abort(503, description="Database service is unavailable.")
    return db


def _rows(cursor):
    return cursor.fetchall()


def _commit(db):
    # Keep the audit event in the same transaction as the admin write. If the
    # audit table is unavailable, roll back rather than silently lose the log.
    cur = db.cursor()
    try:
        endpoint = request.endpoint or "unknown"
        write_audit_log(
            cur,
            actor_user_id=session.get("user_id"),
            event_type=f"admin_api.{endpoint}",
            resource_type="admin_api",
            resource_id=request.path,
            details={"method": request.method},
        )
    finally:
        cur.close()
    db.commit()


def _rollback(db):
    try:
        db.rollback()
    except Exception:
        pass


@admin_api.before_request
def admin_only():
    if session.get("role") != "admin" or not session.get("user_id"):
        abort(403)


@admin_api.get("/csrf")
def get_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return jsonify(csrf_token=token)


@admin_api.get("/students")
def list_students():
    db = _db(); cur = db.cursor(dictionary=True)
    try:
        cur.execute("""SELECT s.student_id,s.user_id,s.roll_number,s.full_name,s.course,
                              s.semester,s.section,u.email,u.username,u.is_active
                       FROM students s JOIN users u ON u.user_id=s.user_id
                       ORDER BY s.student_id ASC""")
        return jsonify(items=_rows(cur))
    finally:
        cur.close(); db.close()


@admin_api.post("/students")
def create_student():
    data = _payload()
    username = _required(data, "username", 50)
    email = _required(data, "email", 100).lower()
    password = data.get("password")
    if not isinstance(password, str) or not password or len(password) > 1024:
        abort(400, description="A password is required (maximum 1024 characters).")
    roll = _required(data, "roll_number", 30)
    name = _required(data, "full_name", 100)
    if not EMAIL_RE.match(email): abort(400, description="A valid email address is required.")
    if len(password) < 10: abort(400, description="Password must contain at least 10 characters.")
    semester = _positive_int(data, "semester", required=False)
    db = _db(); cur = db.cursor()
    try:
        cur.execute("INSERT INTO users(username,email,password_hash,role) VALUES(%s,%s,%s,'student')",
                    (username,email,generate_password_hash(password)))
        user_id = cur.lastrowid
        cur.execute("""INSERT INTO students(user_id,roll_number,full_name,course,semester,section)
                       VALUES(%s,%s,%s,%s,%s,%s)""",
                    (user_id,roll,name,(data.get("course") or None),semester,(data.get("section") or None)))
        student_id = cur.lastrowid
        _commit(db)
        return jsonify(student_id=student_id,user_id=user_id,message="Student created."),201
    except Exception:
        _rollback(db); raise
    finally:
        cur.close(); db.close()


@admin_api.put("/students/<int:student_id>")
def update_student(student_id):
    data = _payload()
    allowed = {"roll_number", "full_name", "course", "semester", "section"}
    if not set(data).intersection(allowed): abort(400, description="No editable student fields supplied.")
    fields=[]; values=[]
    for key in allowed.intersection(data):
        value=data[key]
        if key == "semester" and value not in (None, ""):
            try: value=int(value)
            except (TypeError,ValueError): abort(400,description="semester must be an integer.")
            if not 1 <= value <= 20: abort(400,description="semester is outside the accepted range.")
        if isinstance(value,str): value=value.strip() or None
        if key in ("roll_number","full_name") and not value: abort(400,description=f"{key} cannot be empty.")
        fields.append(f"{key}=%s"); values.append(value)
    values.append(student_id)
    db=_db(); cur=db.cursor()
    try:
        cur.execute(f"UPDATE students SET {', '.join(fields)} WHERE student_id=%s",tuple(values))
        if cur.rowcount == 0:
            cur.execute("SELECT student_id FROM students WHERE student_id=%s",(student_id,))
            if not cur.fetchone(): abort(404)
        _commit(db)
        return jsonify(message="Student updated.")
    except Exception:
        _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.get("/teachers")
def list_teachers():
    db=_db(); cur=db.cursor(dictionary=True)
    try:
        cur.execute("""SELECT t.teacher_id,t.user_id,t.employee_id,t.full_name,t.department,
                              u.email,u.username,u.is_active
                       FROM teachers t JOIN users u ON u.user_id=t.user_id
                       ORDER BY t.full_name,t.employee_id""")
        return jsonify(items=_rows(cur))
    finally: cur.close(); db.close()


@admin_api.post("/teachers")
def create_teacher():
    data=_payload(); username=_required(data,"username",50); email=_required(data,"email",100).lower()
    password=data.get("password"); employee=_required(data,"employee_id",30); name=_required(data,"full_name",100)
    if not isinstance(password,str) or not password or len(password)>1024: abort(400,description="A password is required (maximum 1024 characters).")
    if not EMAIL_RE.match(email): abort(400,description="A valid email address is required.")
    if len(password)<10: abort(400,description="Password must contain at least 10 characters.")
    db=_db(); cur=db.cursor()
    try:
        cur.execute("INSERT INTO users(username,email,password_hash,role) VALUES(%s,%s,%s,'teacher')",
                    (username,email,generate_password_hash(password)))
        user_id=cur.lastrowid
        cur.execute("INSERT INTO teachers(user_id,employee_id,full_name,department) VALUES(%s,%s,%s,%s)",
                    (user_id,employee,name,data.get("department") or None))
        teacher_id=cur.lastrowid; _commit(db)
        return jsonify(teacher_id=teacher_id,user_id=user_id,message="Teacher created."),201
    except Exception:
        _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.put("/teachers/<int:teacher_id>")
def update_teacher(teacher_id):
    data=_payload(); allowed={"employee_id","full_name","department"}
    if not set(data).intersection(allowed): abort(400,description="No editable teacher fields supplied.")
    fields=[]; values=[]
    for key in allowed.intersection(data):
        value=data[key].strip() if isinstance(data[key],str) else data[key]
        if key in ("employee_id","full_name") and not value: abort(400,description=f"{key} cannot be empty.")
        fields.append(f"{key}=%s"); values.append(value or None)
    values.append(teacher_id); db=_db(); cur=db.cursor()
    try:
        cur.execute(f"UPDATE teachers SET {', '.join(fields)} WHERE teacher_id=%s",tuple(values))
        if cur.rowcount==0:
            cur.execute("SELECT teacher_id FROM teachers WHERE teacher_id=%s",(teacher_id,))
            if not cur.fetchone(): abort(404)
        _commit(db); return jsonify(message="Teacher updated.")
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.get("/classes")
def list_classes():
    db=_db(); cur=db.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM class_sections ORDER BY academic_year DESC,semester,class_name,section")
        return jsonify(items=_rows(cur))
    finally: cur.close(); db.close()


@admin_api.post("/classes")
def create_class():
    data=_payload(); name=_required(data,"class_name",100); section=_required(data,"section",20)
    year=_required(data,"academic_year",20); semester=_positive_int(data,"semester")
    db=_db(); cur=db.cursor()
    try:
        cur.execute("INSERT INTO class_sections(class_name,semester,section,academic_year) VALUES(%s,%s,%s,%s)",(name,semester,section,year))
        class_id=cur.lastrowid; _commit(db)
        return jsonify(class_id=class_id,message="Class created."),201
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.get("/subjects")
def list_subjects():
    db=_db(); cur=db.cursor(dictionary=True)
    try:
        cur.execute("SELECT * FROM subjects ORDER BY subject_name,subject_code")
        return jsonify(items=_rows(cur))
    finally: cur.close(); db.close()


@admin_api.post("/subjects")
def create_subject():
    data=_payload(); code=_required(data,"subject_code",30); name=_required(data,"subject_name",100)
    credits=data.get("credits",0)
    try: credits=int(credits)
    except (TypeError,ValueError): abort(400,description="credits must be an integer.")
    if not 0 <= credits <= 30: abort(400,description="credits must be between 0 and 30.")
    db=_db(); cur=db.cursor()
    try:
        cur.execute("INSERT INTO subjects(subject_code,subject_name,credits) VALUES(%s,%s,%s)",(code,name,credits))
        subject_id=cur.lastrowid; _commit(db)
        return jsonify(subject_id=subject_id,message="Subject created."),201
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.put("/classes/<int:class_id>")
def update_class(class_id):
    data=_payload(); allowed={"class_name","semester","section","academic_year"}
    if not set(data).intersection(allowed): abort(400,description="No editable class fields supplied.")
    fields=[]; values=[]
    for key in allowed.intersection(data):
        value=data[key]
        if key == "semester":
            try: value=int(value)
            except (TypeError,ValueError): abort(400,description="semester must be an integer.")
            if value <= 0 or value > 20: abort(400,description="semester is outside the accepted range.")
        if isinstance(value,str): value=value.strip()
        if not value: abort(400,description=f"{key} cannot be empty.")
        fields.append(f"{key}=%s"); values.append(value)
    values.append(class_id); db=_db(); cur=db.cursor()
    try:
        cur.execute(f"UPDATE class_sections SET {', '.join(fields)} WHERE class_id=%s",tuple(values))
        if cur.rowcount==0:
            cur.execute("SELECT class_id FROM class_sections WHERE class_id=%s",(class_id,))
            if not cur.fetchone(): abort(404)
        _commit(db); return jsonify(message="Class updated.")
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.put("/subjects/<int:subject_id>")
def update_subject(subject_id):
    data=_payload(); allowed={"subject_code","subject_name","credits"}
    if not set(data).intersection(allowed): abort(400,description="No editable subject fields supplied.")
    fields=[]; values=[]
    for key in allowed.intersection(data):
        value=data[key]
        if key == "credits":
            try: value=int(value)
            except (TypeError,ValueError): abort(400,description="credits must be an integer.")
            if not 0 <= value <= 30: abort(400,description="credits must be between 0 and 30.")
        elif isinstance(value,str): value=value.strip()
        if key != "credits" and not value: abort(400,description=f"{key} cannot be empty.")
        fields.append(f"{key}=%s"); values.append(value)
    values.append(subject_id); db=_db(); cur=db.cursor()
    try:
        cur.execute(f"UPDATE subjects SET {', '.join(fields)} WHERE subject_id=%s",tuple(values))
        if cur.rowcount==0:
            cur.execute("SELECT subject_id FROM subjects WHERE subject_id=%s",(subject_id,))
            if not cur.fetchone(): abort(404)
        _commit(db); return jsonify(message="Subject updated.")
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.post("/enrollments")
def create_enrollment():
    data=_payload(); student_id=_positive_int(data,"student_id"); subject_id=_positive_int(data,"subject_id"); class_id=_positive_int(data,"class_id")
    db=_db(); cur=db.cursor()
    try:
        cur.execute("INSERT INTO enrollments(student_id,subject_id,class_id) VALUES(%s,%s,%s)",(student_id,subject_id,class_id))
        enrollment_id=cur.lastrowid; _commit(db)
        return jsonify(enrollment_id=enrollment_id,message="Student enrolled."),201
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()


@admin_api.get("/teacher-assignments")
def list_teacher_assignments():
    db=_db(); cur=db.cursor(dictionary=True)
    try:
        cur.execute("""SELECT a.assignment_id,t.teacher_id,t.employee_id,t.full_name AS teacher_name,
                              s.subject_id,s.subject_code,s.subject_name,c.class_id,c.class_name,c.semester,c.section,c.academic_year
                       FROM teacher_subject_assignments a
                       JOIN teachers t ON t.teacher_id=a.teacher_id
                       JOIN subjects s ON s.subject_id=a.subject_id
                       JOIN class_sections c ON c.class_id=a.class_id
                       ORDER BY t.full_name,s.subject_name,c.class_name""")
        return jsonify(items=_rows(cur))
    finally: cur.close(); db.close()


@admin_api.post("/teacher-assignments")
def create_teacher_assignment():
    data=_payload(); teacher_id=_positive_int(data,"teacher_id"); subject_id=_positive_int(data,"subject_id"); class_id=_positive_int(data,"class_id")
    db=_db(); cur=db.cursor()
    try:
        cur.execute("INSERT INTO teacher_subject_assignments(teacher_id,subject_id,class_id) VALUES(%s,%s,%s)",(teacher_id,subject_id,class_id))
        assignment_id=cur.lastrowid; _commit(db)
        return jsonify(assignment_id=assignment_id,message="Teacher assignment created."),201
    except Exception: _rollback(db); raise
    finally: cur.close(); db.close()

# Batch Management API
# A batch is represented by the existing class_sections row. This preserves
# foreign keys used by enrollments, teacher assignments and attendance sessions.
@admin_api.get("/batches")
def list_batches():
    db = _db(); cur = db.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT c.class_id AS batch_id, c.class_id, c.class_name AS batch_name,
                   c.class_name, c.semester, c.section, c.academic_year,
                   COUNT(DISTINCT e.student_id) AS student_count,
                   COUNT(DISTINCT a.teacher_id) AS teacher_count,
                   COUNT(DISTINCT e.subject_id) AS subject_count
            FROM class_sections c
            LEFT JOIN enrollments e ON e.class_id = c.class_id
            LEFT JOIN teacher_subject_assignments a ON a.class_id = c.class_id
            GROUP BY c.class_id, c.class_name, c.semester, c.section, c.academic_year
            ORDER BY c.academic_year DESC, c.semester, c.class_name, c.section
        """)
        return jsonify(items=_rows(cur))
    finally:
        cur.close(); db.close()


@admin_api.post("/batches")
def create_batch():
    data = _payload()
    name = _required(data, "batch_name", 100)
    section = _required(data, "section", 20)
    year = _required(data, "academic_year", 20)
    semester = _positive_int(data, "semester")
    db = _db(); cur = db.cursor()
    try:
        cur.execute(
            """INSERT INTO class_sections(class_name, semester, section, academic_year)
               VALUES(%s, %s, %s, %s)""",
            (name, semester, section, year),
        )
        batch_id = cur.lastrowid
        _commit(db)
        return jsonify(batch_id=batch_id, class_id=batch_id, message="Batch created."), 201
    except Exception:
        _rollback(db); raise
    finally:
        cur.close(); db.close()


@admin_api.put("/batches/<int:batch_id>")
def update_batch(batch_id):
    data = _payload()
    fields = []
    values = []
    allowed = {"batch_name", "semester", "section", "academic_year"}
    if not set(data).intersection(allowed):
        abort(400, description="No editable batch fields supplied.")
    for key in allowed.intersection(data):
        value = data[key]
        if key == "batch_name":
            value = _required(data, key, 100)
            fields.append("class_name=%s")
        elif key == "semester":
            value = _positive_int(data, key)
            fields.append("semester=%s")
        elif key == "section":
            value = _required(data, key, 20)
            fields.append("section=%s")
        else:
            value = _required(data, key, 20)
            fields.append("academic_year=%s")
        values.append(value)
    values.append(batch_id)
    db = _db(); cur = db.cursor()
    try:
        cur.execute(
            f"UPDATE class_sections SET {', '.join(fields)} WHERE class_id=%s",
            tuple(values),
        )
        if cur.rowcount == 0:
            cur.execute("SELECT class_id FROM class_sections WHERE class_id=%s", (batch_id,))
            if not cur.fetchone():
                abort(404, description="Batch not found.")
        _commit(db)
        return jsonify(message="Batch updated.")
    except Exception:
        _rollback(db); raise
    finally:
        cur.close(); db.close()
