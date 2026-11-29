# AttendAI Source Audit – 27 November 2026

## Uploaded archives
All four supplied ZIP archives were readable and passed `ZipFile.testzip()` integrity checks:
- AttendAI_Backend(2).zip
- AttendAI_Frontend(2).zip
- QR Code attendance system(1).zip
- smart-attendance-system-face-recognition-main(1).zip

The QR reference archive is approximately 127 MB and contains an MP4, student workbook files, and student image files in addition to source code.

## Current AttendAI backend routes observed
- `/`, `/health`, `/db-test`, `/login`, `/logout`
- Student: dashboard, attendance, profile, face registration, QR scan, QR verification, face verification
- Teacher: dashboard, student template/import, QR session creation, live attendance listing, reports, session completion
- Admin: attendance backfill, dashboard, user listing/toggle, teacher template/import, settings

## Database tables observed
`users`, `students`, `teachers`, `subjects`, `class_sections`, `enrollments`, `attendance_sessions`, `attendance_records`, `face_profiles`, `ml_predictions`, `teacher_subject_assignments`, `notifications`.

`attendance_records` already has a unique key on `(session_id, student_id)`. The schema has QR and face verification flags, but no dedicated `attendance_method`, OTP, or audit-log table in the supplied schema.

## Reference-project findings
### QR reference
The reference uses a local Excel workbook and in-memory attendance dictionary. Its QR payload contains a roll number rather than an unpredictable session token, and the implementation has no server-side QR expiry. It also contains hard-coded login/email credentials. It must be treated as a feature reference only, not copied into the production AttendAI authentication or attendance flow.

### Face reference
The reference is a Tkinter/OpenCV desktop program that reads local image files and writes monthly Excel attendance. It includes a hard-coded teacher password. It marks unrecorded students absent when the camera loop exits, which conflicts with AttendAI's requirement that only explicit teacher session closure may finalize absences. It is not suitable for direct integration without redesign.

## Preservation decisions
- Keep the existing AttendAI schema and its uniqueness constraints.
- Keep the existing secure session, CSRF, role guard, face upload validation, encrypted embedding, roster import and historical backfill logic.
- Do not import reference-project hard-coded credentials, Excel state, local attendance dictionary, or camera-exit absent marking.
- Integrate reference features through the AttendAI database and teacher/student authorization model.

## Security and privacy observations
- The QR reference and face reference contain hard-coded credentials. Treat those credentials as exposed: revoke/rotate them before any reuse. Their values are intentionally not reproduced here.
- The QR archive contains student workbook/image assets. Do not publish or upload those assets to a public repository; confirm consent and remove real personal data from demonstration copies.
- Current AttendAI security review already documents limitations around process-local rate limiting, liveness detection, biometric retention/consent, MFA/password recovery, TLS deployment, and unavailable live integration tests.

## Test observations
Running the backend's test files without the frontend overlay initially produced missing-template/static-file failures because the backend and frontend were delivered as separate archives. With the two source trees combined and a safe `.env.example` added, the test suite completed with 99 passing tests.

## ZIP 1 implementation update (2026-11-27)

### Added
- `modules/admin_management.py`: admin-only API endpoints for listing/creating/updating students and teachers, listing/creating/updating class sections and subjects, enrolling students, and assigning teachers to classes/subjects.
- `GET /api/admin/csrf`: returns the current admin session CSRF token for JSON API clients.
- `API_REFERENCE.md`: endpoint contracts, request examples, security requirements and data-retention notes.

### Design decisions
- Existing MySQL schema and attendance tables are retained; no destructive schema changes were introduced.
- Related user/profile creation is transactional.
- Passwords are hashed with Werkzeug.
- SQL values are parameterized. Dynamic update column names are selected only from fixed allow-lists.
- Core academic records are not hard-deleted by these endpoints; account deactivation remains the safe access-revocation mechanism.
- Frontend wiring remains part of ZIP 4 because the supplied frontend is a separate archive.

### Validation
- `compileall` completed successfully for the ZIP 1 Python source, modules, tests and tools.
- Selected backend regression checks: 52 passed.
- Full Flask/MySQL runtime tests were not possible in the build container because Flask and mysql-connector are not installed and external package installation is unavailable.
- Live database CRUD and schema compatibility still require execution against a backed-up local MySQL instance.
