"""Interactively provision one AttendAI account without bundled credentials.

Teacher and student profiles are created with their user account. Student
subject/class enrollment remains an explicit teacher-roster workflow.
"""

from getpass import getpass
import re

import mysql.connector
from werkzeug.security import generate_password_hash

from config import Config


def _prompt_required(label):
    value = input(f"{label}: ").strip()
    if not value:
        raise ValueError(f"{label} is required.")
    return value


def create_account():
    if not Config.MYSQL_PASSWORD:
        raise RuntimeError("MYSQL_PASSWORD is not configured. Set it in .env first.")

    username = _prompt_required("Username")
    email = _prompt_required("Email").lower()
    if (
        len(username) > 50
        or len(email) > 100
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)
    ):
        raise ValueError(
            "Enter a username (max 50 chars) and a valid email (max 100 chars)."
        )

    role = _prompt_required("Role (admin/teacher/student)").lower()
    if role not in {"admin", "teacher", "student"}:
        raise ValueError("Role must be admin, teacher or student.")

    password = getpass("Password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if len(password) < 12 or password != confirmation:
        raise ValueError("Passwords must match and contain at least 12 characters.")

    profile = {}
    if role == "teacher":
        profile = {
            "employee_id": _prompt_required("Employee ID"),
            "full_name": _prompt_required("Teacher full name"),
            "department": _prompt_required("Department"),
        }
    elif role == "student":
        profile = {
            "roll_number": _prompt_required("Roll number"),
            "full_name": _prompt_required("Student full name"),
            "course": _prompt_required("Course"),
            "semester": int(_prompt_required("Semester")),
            "section": _prompt_required("Section"),
        }
        if profile["semester"] < 1:
            raise ValueError("Semester must be a positive number.")

    db = cursor = None
    try:
        db = mysql.connector.connect(
            host=Config.MYSQL_HOST,
            port=Config.MYSQL_PORT,
            user=Config.MYSQL_USER,
            password=Config.MYSQL_PASSWORD,
            database=Config.MYSQL_DATABASE,
            connection_timeout=5,
            autocommit=False,
        )
        cursor = db.cursor()
        cursor.execute(
            "SELECT user_id FROM users WHERE username=%s OR email=%s LIMIT 1",
            (username, email),
        )
        if cursor.fetchone():
            raise ValueError("That username or email is already registered.")

        cursor.execute(
            "INSERT INTO users(username,email,password_hash,role) VALUES(%s,%s,%s,%s)",
            (username, email, generate_password_hash(password), role),
        )
        user_id = cursor.lastrowid

        if role == "teacher":
            cursor.execute(
                "INSERT INTO teachers(user_id,employee_id,full_name,department) VALUES(%s,%s,%s,%s)",
                (
                    user_id,
                    profile["employee_id"],
                    profile["full_name"],
                    profile["department"],
                ),
            )
        elif role == "student":
            cursor.execute(
                "INSERT INTO students(user_id,roll_number,full_name,course,semester,section) VALUES(%s,%s,%s,%s,%s,%s)",
                (
                    user_id,
                    profile["roll_number"],
                    profile["full_name"],
                    profile["course"],
                    profile["semester"],
                    profile["section"],
                ),
            )

        db.commit()
        print(
            f"Created {role} account for {email}. No password was printed or stored in this script."
        )
        if role == "student":
            print(
                "Assign the student to the correct subject/class through the teacher roster workflow."
            )
        elif role == "teacher":
            print(
                "Assign the teacher to subject/class pairs through the admin teacher roster workflow."
            )
    except Exception:
        if db:
            db.rollback()
        raise
    finally:
        if cursor:
            cursor.close()
        if db:
            db.close()


if __name__ == "__main__":
    try:
        create_account()
    except (ValueError, RuntimeError, mysql.connector.Error) as exc:
        raise SystemExit(f"Account creation failed: {exc}") from exc
