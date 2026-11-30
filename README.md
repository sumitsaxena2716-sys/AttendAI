# AttendAI — Smart Attendance Management System

A Flask + MySQL web application for role-based attendance management using time-limited QR sessions, registered face matching, attendance reporting and transparent attendance-risk insights.

> **Important limitations:** Face matching requires the optional native `dlib`/`face-recognition` stack and a working camera/file capture. This implementation does not provide certified liveness detection, anti-spoofing, emotion recognition, academic-grade performance prediction or a trained attendance forecasting model. A face match is not proof of liveness. Do not use this system as the sole basis for disciplinary or academic decisions. Obtain informed consent before collecting biometric data and follow applicable privacy/data-protection rules.

## Implemented functionality

- Student, teacher and admin role-based login.
- Password hashes using Werkzeug's supported password hashing.
- CSRF validation for all POST requests, secure server-side role checks and security headers.
- Student attendance summary, subject breakdown, recent records and profile.
- Teacher-generated random QR tokens with a five-minute expiry.
- QR session, enrollment and duplicate-attendance validation.
- Face profile registration and face matching through `face-recognition` when installed.
- Attendance is recorded only after OTP plus one additional factor succeeds: either QR verification or face verification. The QR path is OTP + QR; the face path is OTP + registered-face match. QR and face are alternatives, not both mandatory in the same attendance attempt.
- Teacher session list, session completion, automatic absent-record finalization for enrolled students without an existing result, and attendance reports.
- Admin account creation and account activation/deactivation.
- Attendance percentage and transparent threshold-based risk insight.
- Responsive shared layout, navigation, favicon and custom error pages.

## Requirements

- Python 3.10 x64 recommended on Windows.
- MySQL 8.0+.
- For face matching on Windows, a working C++ build toolchain may be needed when installing `dlib`. The developer has previously installed `face-recognition` successfully in their own Python 3.10 environment.
- Camera access requires HTTPS in production; browsers generally allow localhost for development.

## Setup (Windows PowerShell)

```powershell
cd AttendAI
py -3.10 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set a unique, randomly generated `SECRET_KEY` of at least 32 characters, MySQL credentials and `APP_BASE_URL`. The application refuses to start if the key is missing or shorter than 32 characters, even when `TESTING` is enabled; there is no built-in fallback key. Generate a secret and biometric encryption key with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the first output as `SECRET_KEY` and the second as `FACE_ENCRYPTION_KEY`. Back up the encryption key securely: losing it makes stored face encodings permanently unreadable. Never rotate it without a planned biometric-data re-encryption migration.

## Database setup

1. Start MySQL.
2. Create the database and base tables using `database/schema.sql` (this script creates the database if absent; it does not drop existing data).
3. Create a dedicated application database user rather than using MySQL `root`, and grant only the privileges required on `attendai_db`.
4. Apply the migrations appropriate to the schema you installed. For a fresh database created from the supplied current `database/schema.sql`:
   - Run `database/migrations/001_indexes.sql` once. It creates indexes and is not intended to be rerun.
   - Run `database/migrations/003_qr_otp_attendance.sql` to add the attendance method and OTP tables.
   - Run `database/migrations/004_security_audit_logs.sql` to create the audit-log table.
   - Skip migration 002 because the supplied current schema already creates `teacher_subject_assignments`.
   - Skip migration 005 because the supplied current schema already creates `users.must_change_password`.

   For an existing database, inspect its actual tables, columns and indexes before applying any migration. Migration 001 and migration 005 are not safe to rerun blindly. Migration 003 checks for the attendance-method column and creates its OTP tables if absent; migration 004 creates its table if absent. Back up the database before applying schema changes. Never drop or recreate an existing populated database as part of an upgrade.
5. Create an initial account interactively with `python database/create_test_users.py`. The script prompts for role, profile details and a password using hidden terminal input; it contains no bundled demo credentials. Add student enrollments after creation, and assign teacher subject/class pairs through the admin teacher roster workflow.

Example teacher assignment after the relevant rows exist:

```sql
INSERT INTO teacher_subject_assignments (teacher_id, subject_id, class_id)
VALUES (1, 1, 1);
```

Example least-privilege database user (run as a MySQL administrator and replace the password):

```sql
CREATE USER 'attendai_app'@'localhost' IDENTIFIED BY 'replace-with-a-long-unique-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON attendai_db.* TO 'attendai_app'@'localhost';
FLUSH PRIVILEGES;
```

## Run locally

```powershell
python app.py
```

Open `http://127.0.0.1:5000`. To scan QR codes from another device on the same Wi-Fi, set `APP_BASE_URL` to the computer's LAN URL (for example `http://192.168.x.x:5000`) and set `APP_HOST=0.0.0.0` for local network testing, and allow the port through the local firewall. Do not expose the development server to the public internet.

## Face registration and attendance flow

1. Admin provisions student and teacher accounts/profiles and student enrollments.
2. Student logs in and opens Profile → Register / Update Face.
3. Student captures one clear face image. The app extracts a 128-dimensional encoding and stores it encrypted using Fernet; the uploaded image itself is not saved.
4. Teacher creates an active attendance session and generates its OTP. The QR session has a five-minute expiry; the OTP cannot remain valid beyond the session expiry.
5. The student chooses one of two verification paths:
   - **QR path:** scan the active session QR, then submit the session OTP. Successful QR + OTP verification marks attendance.
   - **Face path:** enter the session ID and OTP, then complete face verification against the registered face profile. Successful OTP + face verification marks attendance.
6. OTP-only submission does not mark attendance. The OTP is consumed only after the selected second factor succeeds. A unique database constraint prevents more than one attendance record for the same student and session.

The two paths are alternatives: a student does not need to pass both QR and face verification in one attempt. Face matching is not liveness detection and may be vulnerable to presentation attacks; see the limitations below.

Face encodings are biometric data and must be treated as sensitive. Provide a clear consent/retention policy and a process to remove a user's biometric profile before real-world deployment.

## Tests

Run:

```powershell
pytest -q
python -m py_compile app.py config.py modules\database.py modules\face\__init__.py modules\ml\__init__.py
```

The automated suite includes unit tests for attendance insights, threshold calculations, input handling and source-level safety invariants. A live MySQL integration test and browser/camera test require a configured MySQL service and local camera/browser environment; they must be run before deployment.

## Production deployment checklist

- Set `SECRET_KEY` to a cryptographically random value of at least 32 characters. Startup fails if it is missing/too short; no default or test fallback is accepted. Set `SESSION_COOKIE_SECURE=true` behind HTTPS.
- Set `APP_BASE_URL` to the HTTPS canonical URL.
- Use a dedicated least-privilege DB account, TLS to MySQL where applicable, backups and monitoring.
- Deploy with a production WSGI server (e.g. Gunicorn on Linux); never use Flask's built-in server or debug mode publicly.
- Configure trusted reverse-proxy behavior, HTTPS, log rotation, rate limiting at the proxy/application gateway and database backups.
- Review privacy notice, biometric consent, retention/deletion, accessibility and institutional policy.
- Perform browser-based tests with real test accounts and camera devices.

## Known gaps / risks to resolve before production

- No liveness or presentation-attack detection; printed photos/screens may fool face matching.
- No automated password-reset/email flow; no mail provider is configured.
- Teacher subject/class assignments are supported by `teacher_subject_assignments` in the supplied current schema. Apply migration 002 only to an older database where that table is absent; do not rerun migrations blindly.
- There is no general-purpose admin create/edit user form. Teacher accounts are provisioned through the admin Excel import; student accounts and enrollments are provisioned through the assigned teacher Excel import.
- No trained student-performance model or time-series attendance forecast is included because the supplied schema contains no marks/grades dataset or training labels. Current risk insights are transparent threshold rules, not machine-learned predictions. Existing historical completed sessions are not automatically backfilled with absent records; review/backfill legacy attendance data separately before relying on historical percentages.
- The local environment used for this package build did not have Flask/MySQL Connector installed and network package installation was unavailable. Therefore live Flask/MySQL, camera and end-to-end browser tests could not be executed here. Run the setup and tests above in the target Windows environment.


## Additional implementation boundaries

- The admin management API endpoints are present in the backend, but the supplied frontend does not currently provide a complete CRUD interface wired to all of those endpoints.
- The `audit_logs` table is created by migration 004, but the current application code does not yet write general application events to that table. Do not treat the table's existence as proof of active audit-event recording.
- Notification records can be retrieved by the application, but a complete notification-generation and delivery workflow is not included.
- Current analytics are attendance summaries and transparent threshold-based insights. No trained ML model is included.

## Excel roster import (new)

- Admins can import teacher rosters from **User Management → Import Teachers from Excel**.
- Teachers can import students from **Student Management → Import Students from Excel**.
- Download the matching `.xlsx` template from each screen before preparing the college roster.
- Teacher roster columns: `employee_id, teacher_name, email, department, subject_code, subject_name, class_name, semester, section, academic_year`.
- Student roster columns: `roll_number, full_name, email, course, semester, section`.
- Teacher imports create/update subject and class records and link teachers to those classes/subjects.
- Student imports are limited to the logged-in teacher's assigned subject/class and create the corresponding enrollment.
- New accounts receive randomly generated temporary passwords displayed once after import. Save them securely and distribute them through an approved private channel.
- `.xlsx` only; maximum 2 MB and 500 data rows. Duplicate identifiers/emails and mismatched class sections are rejected.
- Install the new dependency with `pip install -r requirements.txt`.

The roster importer uses the existing `users`, `teachers`, `students`, `subjects`, `class_sections`, `teacher_subject_assignments`, and `enrollments` tables. No database migration is required for this feature.

## Phase 1 security hardening notes

- Login, face registration and face verification are limited to five attempts per 15-minute window per process. This in-memory limiter is intended as a local baseline only: for multi-worker or multi-host production, configure equivalent limits at a trusted reverse proxy/API gateway or use shared rate-limit storage. It resets on application restart.
- Face uploads are checked by decoded file format and dimensions (64×64 minimum, 20 megapixel maximum) before native face processing. XLSX files are checked for ZIP expansion and compression-ratio abuse before workbook parsing.
- Face attendance revalidates that the authenticated student remains enrolled in the session's exact subject/class at final submission. The database unique constraint remains the authoritative duplicate guard.
- See `reports/PHASE1_PROJECT_AUDIT.md`, `reports/SECURITY_REVIEW.md` and `reports/TEST_REPORT.md` for the exact scope and unexecuted environment checks.


### Historical attendance backfill (admin-only)

Admins can open **Historical backfill** from the sidebar to review completed sessions with missing attendance rows. Because the schema does not store enrollment effective dates or historical roster snapshots, the tool does **not** infer a historical roster from today's enrollments. The preview lists all student profiles, including students who are no longer currently enrolled; the administrator must manually select only the students confirmed by the official register for that session date. No students are preselected. The administrator must type `BACKFILL` and confirm the roster checkbox. The transaction inserts `absent` only for selected students who do not already have a record. Existing present, late, absent or rejected records are preserved. The operation is limited to one completed session at a time and is logged.

## Admin academic management UI

Administrators can open `/admin/academic-management` to manage students, teachers,
classes, subjects, student enrollments, and teacher-subject-class assignments.
The page uses the `/api/admin/*` endpoints, obtains a session-bound CSRF token from
`GET /api/admin/csrf`, and sends it in `X-CSRF-Token` for every state-changing request.
All POST, PUT, PATCH, and DELETE requests are covered by the application's global
CSRF guard. Existing records are not hard-deleted through this interface.


## Latest feature update (2026-11-30)

- Admin and authorized teachers can issue one-time temporary student passwords; admins can reset non-self user accounts. Password hashes are never displayed. Temporary credentials are shown once and the account is forced to change password on next login.
- Teacher attendance exports are color-coded: Present=green, Late=yellow, Absent=red, Rejected=grey, Teacher Approved=blue. Session-specific and consolidated Excel exports are available.
- Teacher reports include subject, daily and monthly attendance summaries and attendance percentages.
- Expired five-minute QR sessions are finalized when the teacher live-attendance workspace polls; missing enrolled students are marked Absent. Completed sessions are locked, with a reason-required correction workflow and audit logging.
- Batch directory and low-attendance watchlist/CSV export remain available.

### One additive database migration

Before using the Teacher Approved status, run `database/migrations/006_teacher_approved_attendance.sql` once in MySQL Workbench against `attendai_db`. This only expands the attendance status ENUM; it does not delete or rewrite existing attendance records. Existing migrations 004 (audit logs) and 005 (temporary password flag) must also already be applied. Do not drop or recreate the database.

**Security:** Original passwords cannot be retrieved because only salted hashes are stored. Use Reset Password to issue a one-time temporary password.
