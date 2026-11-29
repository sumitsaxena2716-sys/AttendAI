# AttendAI — Phase 1 Backend Audit & Security Remediation

**Source inspected:** `app(5)(1).zip` (70 archive entries; Flask + MySQL project)

**Phase status:** Code-level remediation completed for the Phase 1 scope; deployment verification remains blocked pending the user's Windows/MySQL/face-recognition environment.

## 1. Existing architecture and working features

- Flask application with separate Admin, Teacher and Student routes.
- MySQL connector helper; schema includes users, students, teachers, subjects, class sections, enrollments, attendance sessions/records, face profiles, ML insights and notifications.
- Password hashing using Werkzeug; server-side role checks.
- Session-bound CSRF validation on POST requests; POST-only logout.
- Time-limited QR sessions (five-minute expiry), class enrollment checks and unique `(session_id, student_id)` attendance constraint.
- Face profile encoding and Fernet-encrypted embedding storage; raw uploaded image is not stored.
- Teacher-to-subject/class assignment table and scoped teacher queries.
- Excel roster parsing and validation for teacher/student imports.
- Parameterized SQL queries in inspected application routes.
- Existing pytest suite and template/source checks.

## 2. Phase 1 changes made

1. **Login / sensitive endpoint abuse controls**
   - Added a bounded, thread-safe fixed-window limiter: five attempts per 15 minutes for login, face registration and face verification.
   - Login keys are hashed before storage; a successful login clears the matching failed-attempt bucket.
   - Password input is bounded to 1,024 characters.
   - Limiter uses `request.remote_addr`, not untrusted forwarded headers.

2. **Biometric upload hardening**
   - Validate actual image signature/format with Pillow rather than trusting the browser MIME type.
   - Reject images smaller than 64×64 and images above 20 megapixels.
   - Reject malformed images and Pillow decompression-bomb warnings/errors before invoking native face-recognition/dlib decoding.
   - Retain the existing 5 MB byte limit and supported JPEG/PNG/WEBP formats.

3. **Attendance authorization at final write**
   - Face-verification submission now rechecks the student's enrollment against the pending session's exact subject and class.
   - Failed face verification clears the pending attendance session.
   - Duplicate insert races are handled using the existing database unique constraint and a user-safe duplicate message.

4. **Excel parser hardening**
   - Inspect XLSX ZIP container before parsing.
   - Reject workbook expansion above 20 MB, compression ratios above 100:1, and non-XLSX ZIP payloads.
   - Keep existing 2 MB upload cap, 500-row limit and 20-column limit.

5. **Documentation / verification**
   - Added `modules/security.py` and tests for limiter behavior, image validation, XLSX ZIP validation and final enrollment authorization.
   - Updated security and test reports.

## 3. Security controls confirmed in source

- Secret key is required outside test mode; no hardcoded production signing key.
- Database credentials are read from environment variables.
- CSRF checks compare tokens using constant-time comparison.
- Login checks active status and password hashes.
- Session is cleared and rebuilt after successful authentication.
- Role guards are applied to role-specific routes.
- Logout is POST-only.
- SQL uses parameter placeholders in inspected routes.
- Response headers include nosniff, frame denial, referrer policy, permissions policy and CSP.
- Biometric embeddings are encrypted at rest; missing encryption key fails closed.
- Attendance uniqueness is enforced in the database schema.

## 4. Phase 1 test execution

Command: `pytest -q`

- **64 passed**
- **0 failed**
- **0 errors**

Python syntax check:

`python -m py_compile app.py config.py modules/*.py modules/face/__init__.py modules/ml/__init__.py`

Result: passed.

Tests include unit logic, source invariants, template parsing, encrypted embedding round-trip, rate limiter behavior, invalid image rejection, excessive pixel dimensions, malformed XLSX rejection and high-compression XLSX rejection.

## 5. Remaining blockers — do not treat as production-ready

- Flask and `mysql-connector-python` are not installed in this packaging runtime. Therefore Flask test-client routes and live MySQL integration could not be executed here.
- Native `face-recognition`/`dlib` and camera workflows were not run in this runtime. Test with the target Windows/Python environment.
- The new limiter is **per-process memory**. It protects a single app worker but resets on restart and is not shared across Gunicorn workers/hosts. Enforce equivalent limits at a trusted reverse proxy/API gateway or replace with shared Redis/database-backed rate limiting before multi-worker/public deployment.
- No liveness/presentation-attack detection exists. A printed photograph or screen replay may pass face matching. The system must not claim liveness.
- Biometric consent, retention, deletion, audit access and institutional/privacy review remain deployment requirements.
- Password reset, verified email and MFA are not implemented.
- HTTPS/TLS, `SESSION_COOKIE_SECURE=true`, trusted proxy configuration, backups, monitoring and dependency vulnerability scanning remain deployment tasks.
- Full route authorization matrix, live MySQL transaction behavior, browser/mobile layout, cross-device QR and camera tests must be run on the actual target system.

## 6. Database compatibility

No existing table is dropped or renamed. Phase 1 code changes do not require a database migration. Existing unique attendance constraint and existing schema are retained.

## 7. Phase gate

**Code-level Phase 1 work:** complete for this source snapshot.

**Environment-level Phase 1 verification:** pending because the required Flask/MySQL/native face stack and target database are unavailable in this runtime. Do not start production deployment or describe the application as 100% secure until these checks pass.
