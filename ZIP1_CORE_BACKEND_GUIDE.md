# ZIP 1 — Core Backend & Database

## Included
- Existing Flask application and configuration, preserved from the supplied AttendAI backend.
- Existing MySQL schema, migrations, security, face, ML and roster-import modules.
- New admin-only core-management API for students, teachers, class sections, subjects, enrollments and teacher/class/subject assignments.
- API reference, source audit, setup documentation and backend regression tests.

## Integration model
The project was supplied as separate backend and frontend archives. ZIP 1 intentionally contains backend/database code; merge the separately supplied frontend templates and static assets into the same runtime root during final integration (ZIP 4 / ZIP 7). The app expects Flask's default `templates/` and `static/` folders at the application root.

## Setup
1. Use Python 3.10 x64 where possible and MySQL 8+.
2. Create a virtual environment and install `requirements.txt`.
3. Copy `.env.example` to `.env` and set a unique `SECRET_KEY`, MySQL credentials and the face encryption key if using face registration.
4. Back up the existing database before applying any migration.
5. Configure the database account with only the permissions needed by the application.
6. Merge frontend assets before starting the full web app.

## New API
See `API_REFERENCE.md`. All admin APIs require an authenticated admin session and CSRF protection. The API intentionally avoids hard deletion to protect historical attendance and enrollment data.

## Validation status
- Python source compilation and static regression checks are included.
- Full Flask request/database integration tests could not be executed in this build environment because Flask/MySQL connector packages are not installed and network package installation is unavailable.
- MySQL migrations, live database CRUD, and browser workflows must be verified in the user's local environment during integration.

## Important existing policy note
The supplied application currently creates QR sessions with a five-minute expiry (`DATE_ADD(NOW(), INTERVAL 5 MINUTE)`) in its existing QR route. The master specification requests 120 seconds. This is deliberately not changed in ZIP 1; QR expiry policy belongs to ZIP 2 and will be aligned there after explicit integration tests.
