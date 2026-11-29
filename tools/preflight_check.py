"""Read-only local preflight checks for AttendAI before Phase 4.

Run from the project root after installing requirements and configuring .env:
    python tools/preflight_check.py

This script performs no INSERT/UPDATE/DELETE/DDL operations and never prints
secret values. It checks Python dependencies, configuration, MySQL connectivity,
required schema objects, Flask startup, and basic HTTP/security behavior.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:
    pass

results: list[tuple[str, str, str]] = []


def record(name: str, status: str, detail: str) -> None:
    results.append((name, status, detail))
    print(f"[{status}] {name}: {detail}")


# Required application imports. face_recognition is reported separately because
# its native dlib dependency may be unavailable until the optional stack is built.
for module_name in (
    "flask",
    "mysql.connector",
    "dotenv",
    "qrcode",
    "PIL",
    "numpy",
    "cryptography",
    "openpyxl",
):
    try:
        importlib.import_module(module_name)
        record(f"dependency:{module_name}", "PASS", "import successful")
    except Exception as exc:
        record(
            f"dependency:{module_name}", "FAIL", f"import failed ({type(exc).__name__})"
        )

try:
    importlib.import_module("face_recognition")
    record("dependency:face_recognition", "PASS", "face recognition stack available")
except Exception as exc:
    record(
        "dependency:face_recognition",
        "WARN",
        f"face recognition unavailable ({type(exc).__name__}); face workflows will not work",
    )

secret = os.getenv("SECRET_KEY", "").strip()
if len(secret) >= 32 and not secret.lower().startswith("replace-"):
    record("config:SECRET_KEY", "PASS", "configured with sufficient length")
else:
    record(
        "config:SECRET_KEY",
        "FAIL",
        "missing, placeholder, or shorter than 32 characters",
    )

mysql_password = os.getenv("MYSQL_PASSWORD", "")
if mysql_password and not mysql_password.lower().startswith("replace-"):
    record("config:MYSQL_PASSWORD", "PASS", "configured")
else:
    record("config:MYSQL_PASSWORD", "FAIL", "missing or still a placeholder")

fernet_key = os.getenv("FACE_ENCRYPTION_KEY", "")
try:
    from cryptography.fernet import Fernet

    Fernet(fernet_key.encode("ascii"))
    record("config:FACE_ENCRYPTION_KEY", "PASS", "valid Fernet key")
except Exception:
    record("config:FACE_ENCRYPTION_KEY", "FAIL", "missing or invalid Fernet key")

# Read-only DB checks: connection, table inventory, and key columns.
db_ok = False
try:
    import mysql.connector

    connection = mysql.connector.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "attendai_app"),
        password=mysql_password,
        database=os.getenv("MYSQL_DATABASE", "attendai_db"),
        connection_timeout=5,
    )
    cursor = connection.cursor()
    cursor.execute("SELECT VERSION()")
    version = cursor.fetchone()[0]
    cursor.execute("SHOW TABLES")
    tables = {row[0] for row in cursor.fetchall()}
    required_tables = {
        "users",
        "students",
        "teachers",
        "subjects",
        "class_sections",
        "enrollments",
        "attendance_sessions",
        "attendance_records",
        "face_profiles",
        "ml_predictions",
        "teacher_subject_assignments",
        "notifications",
        "audit_logs",
    }
    missing_tables = sorted(required_tables - tables)
    if missing_tables:
        record(
            "mysql:schema_tables",
            "FAIL",
            "missing tables: " + ", ".join(missing_tables),
        )
    else:
        record(
            "mysql:schema_tables",
            "PASS",
            f"all 13 required tables found (MySQL {version})",
        )

    required_columns = {
        "users": {"user_id", "email", "password_hash", "role", "is_active"},
        "students": {"student_id", "user_id", "roll_number", "full_name"},
        "teachers": {"teacher_id", "user_id", "employee_id", "full_name"},
        "attendance_sessions": {
            "session_id",
            "teacher_id",
            "subject_id",
            "class_id",
            "qr_token",
            "qr_expires_at",
            "session_status",
        },
        "attendance_records": {
            "attendance_id",
            "session_id",
            "student_id",
            "attendance_status",
            "qr_verified",
            "face_verified",
        },
        "face_profiles": {"student_id", "face_embedding", "is_verified"},
        "teacher_subject_assignments": {"teacher_id", "subject_id", "class_id"},
        "notifications": {"user_id", "title", "message", "is_read"},
        "audit_logs": {"audit_id", "actor_user_id", "event_type", "resource_type", "resource_id", "details_json", "created_at"},
    }
    missing = []
    for table, expected in required_columns.items():
        if table not in tables:
            continue
        cursor.execute(f"SHOW COLUMNS FROM `{table}`")
        actual = {row[0] for row in cursor.fetchall()}
        if expected - actual:
            missing.append(f"{table}: {', '.join(sorted(expected - actual))}")
    if missing:
        record("mysql:schema_columns", "FAIL", "; ".join(missing))
    else:
        record("mysql:schema_columns", "PASS", "required workflow columns found")
    db_ok = not missing_tables and not missing
    cursor.close()
    connection.close()
except Exception as exc:
    record(
        "mysql:connection",
        "FAIL",
        f"connection/schema check failed ({type(exc).__name__}); verify MySQL service and .env",
    )

# Import app and exercise database-independent HTTP routes with Flask's test client.
try:
    from app import app

    app.config.update(TESTING=True)
    client = app.test_client()
    response = client.get("/health")
    if response.status_code == 200 and response.get_json() == {"status": "ok"}:
        record("flask:/health", "PASS", "HTTP 200 liveness endpoint")
    else:
        record("flask:/health", "FAIL", f"unexpected HTTP {response.status_code}")

    login_response = client.get("/login")
    if login_response.status_code == 200:
        record("flask:/login", "PASS", "login page renders")
    else:
        record("flask:/login", "FAIL", f"unexpected HTTP {login_response.status_code}")

    csp = response.headers.get("Content-Security-Policy", "")
    if csp and response.headers.get("X-Frame-Options") == "DENY":
        record("flask:security_headers", "PASS", "CSP and frame-denial headers present")
    else:
        record("flask:security_headers", "FAIL", "expected security headers missing")

    for path in ("/admin/dashboard", "/teacher/dashboard", "/student/dashboard"):
        protected = client.get(path, follow_redirects=False)
        if protected.status_code in (301, 302, 303):
            record(f"flask:auth_guard:{path}", "PASS", "anonymous request redirected")
        else:
            record(
                f"flask:auth_guard:{path}",
                "FAIL",
                f"unexpected HTTP {protected.status_code}",
            )
except Exception as exc:
    record(
        "flask:startup_http",
        "FAIL",
        f"app import or HTTP smoke test failed ({type(exc).__name__}); check dependencies and SECRET_KEY",
    )

print("\n--- SUMMARY ---")
passed = sum(status == "PASS" for _, status, _ in results)
warned = sum(status == "WARN" for _, status, _ in results)
failed = sum(status == "FAIL" for _, status, _ in results)
print(f"PASS: {passed} | WARN: {warned} | FAIL: {failed}")
print("Database checks:", "completed" if db_ok else "not fully verified")
sys.exit(1 if failed else 0)
