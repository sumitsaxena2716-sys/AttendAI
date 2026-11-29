# AttendAI ZIP 2 — QR Attendance & OTP

## Package contents
- `modules/attendance_engine.py`: common transactional attendance insert/validation service.
- `modules/otp_attendance.py`: cryptographically generated six-digit OTP and PBKDF2-HMAC-SHA256 hashed OTP helpers.
- `database/migrations/003_qr_otp_attendance.sql`: additive schema migration.
- `app.py`: ZIP 2 route integration and shared engine use by the existing QR+face verification path.
- `templates/teacher/qr.html`: updated 120-second QR copy and OTP entry point.
- `templates/teacher/otp.html`, `templates/student/otp.html`: OTP screens.
- `tests/test_qr_otp_module.py`: unit tests.

## Integration
1. Back up the existing project and database.
2. Merge this package into the same combined AttendAI runtime folder, preserving existing files.
3. Run the migration against the configured database:
   `mysql -u <db_user> -p attendai_db < database/migrations/003_qr_otp_attendance.sql`
4. Install existing project requirements; no new third-party dependency is introduced.
5. Start the application using the existing `.env` and run the smoke tests.

## Routes
- `GET /teacher/session/<session_id>/otp`: teacher OTP page.
- `POST /teacher/session/<session_id>/otp`: generate and display a one-time six-digit OTP.
- `GET /student/otp`: student OTP form.
- `POST /student/otp`: verify OTP and mark attendance.

All POST requests remain protected by the application's existing CSRF middleware and login/role checks.

## Policy
- QR session validity: 120 seconds, enforced using MySQL server time.
- OTP validity: 120 seconds, enforced using MySQL server time.
- OTP failed attempts: maximum 5 per student per active OTP; one student's mistakes do not lock out the class.
- OTP is stored as a salted PBKDF2-HMAC-SHA256 hash, not plaintext.
- Generating a new OTP invalidates the previous OTP for that session. Each enrolled student can consume the current OTP once.
- Attendance is recorded through one shared service which checks active session, expiry, enrollment and existing attendance.
- Database unique key `(session_id, student_id)` remains the final concurrent duplicate guard.
- Teacher must explicitly complete the session before absent records are finalized.

## Important compatibility note
The existing application currently uses QR scanning as a gate before face verification. ZIP 2 preserves that established student flow and routes its final face-verified attendance insert through the shared engine. ZIP 2 adds teacher OTP attendance as a separate method. A standalone QR-only mark flow and live webcam recognition are not claimed by this package; those require the planned UI/face integration phases.

## Verification
Automated unit tests cover OTP formatting, hashing, verification, policy constants and attendance-method allowlisting. Live MySQL concurrency, real browser flow and camera hardware must be tested in the target environment before production use.


## Test status
The combined backend/frontend automated suite passed 114 tests in the development workspace. MySQL migration execution and live browser/database verification remain pending in the target environment.
