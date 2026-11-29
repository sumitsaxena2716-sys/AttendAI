# AttendAI Architecture

## High-level components

```mermaid
flowchart TD
    B[Browser: Admin / Teacher / Student] -->|HTTPS in deployment| F[Flask application: app.py]
    F --> AUTH[Authentication, roles, CSRF, request limits]
    F --> QR[QR and OTP workflows]
    F --> FACE[Face registration and image verification]
    F --> ATT[Central attendance engine]
    F --> ML[Analytics helpers]
    AUTH --> DB[(MySQL database)]
    QR --> ATT
    FACE --> ATT
    ATT --> DB
    ML --> DB
    F --> T[Templates, CSS and JavaScript]
```

## Main folders

- `app.py`: Flask routes and request orchestration.
- `config.py`: environment-driven app/database/session configuration.
- `modules/database.py`: MySQL connection helper.
- `modules/attendance_engine.py`: common attendance write/validation path.
- `modules/otp_attendance.py`: OTP generation, hashing and verification helpers.
- `modules/face/`: face image validation, encoding, matching and encrypted embedding helpers.
- `modules/security.py`: login attempt limiter, XLSX upload validation and audit event helper.
- `modules/ml/`: attendance insight helpers and analytics exports.
- `database/schema.sql`: fresh-install schema.
- `database/migrations/`: additive migrations, applied in numeric order.
- `templates/`, `static/`: server-rendered UI and browser assets.
- `tests/`: automated tests.

## Data and trust boundaries

The browser is untrusted. User identity and role are taken from the signed Flask session, not from client-supplied student IDs. QR/OTP expiry, enrollment, session state and duplicate attendance checks are performed server-side. MySQL parameterized queries and database constraints are used by the application code. Face embeddings are encrypted before storage; raw face images are not intended to be retained by the application workflow.
