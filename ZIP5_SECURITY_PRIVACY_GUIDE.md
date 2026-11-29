# AttendAI ZIP 5 – Security & Privacy Guide

## Scope

ZIP 5 is an overlay for the AttendAI project. It builds on ZIP 3 and is compatible with the ZIP 4 UI overlay. It does not replace the application with a separate system.

## Implemented hardening

- Existing password verification continues to use Werkzeug's password-hash verification; no plaintext password storage was added.
- Login attempts use the existing bounded, in-process fixed-window limiter (5 attempts per identity/address per 15 minutes).
- Session signing requires a configured `SECRET_KEY` of at least 32 characters. Sessions are cleared and a fresh CSRF token is created after successful login.
- Existing global POST CSRF validation remains enabled.
- Existing security headers remain in place: content-type sniffing protection, frame denial, referrer policy, permissions policy and CSP.
- Session cookie remains HttpOnly and SameSite=Lax. Set `SESSION_COOKIE_SECURE=true` when deploying behind HTTPS; keep it false only for local HTTP development.
- Upload limits are bounded by Flask's 5 MB request limit. Roster uploads are additionally checked as real XLSX ZIP workbooks (required workbook members and archive integrity), not merely by their filename extension.
- Face uploads retain their existing MIME, byte-size, image-signature, dimension and single-face validation. Face embeddings continue to be encrypted with Fernet; configure `FACE_ENCRYPTION_KEY` and keep it secret.
- Additive `audit_logs` table and metadata-only audit feed for successful login, logout and administrator account status changes.
- Audit feed is admin-only and bounded to a maximum of 100 records per request. It deliberately omits the JSON details payload.

## Files changed

- `app.py` – audit event hooks, XLSX upload validation and admin audit feed.
- `config.py` – form memory/part limits and session refresh/path settings.
- `modules/security.py` – XLSX structure validator and audit insert helper; existing rate limiter retained.
- `database/migrations/004_security_audit_logs.sql` – additive audit table.
- `tests/test_security_hardening.py` – unit tests for upload validation and limiter behavior.
- `.env.example` – production cookie guidance.

## Migration

Back up the database first, then apply `database/migrations/004_security_audit_logs.sql` after migrations 001–003. This migration only creates a new table and does not delete or rewrite existing attendance/user records. It has **not** been executed against a live MySQL database in this environment.

## Run configuration

1. Keep `.env` private and out of Git.
2. Generate `SECRET_KEY` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. Generate `FACE_ENCRYPTION_KEY` with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
4. Set `SESSION_COOKIE_SECURE=true` only when HTTPS is configured.
5. Install pinned dependencies from `requirements.txt`.
6. Apply migration 004 after making a database backup.

## Known limitations / deployment requirements

- The login limiter is process-local. Multi-worker or multi-instance deployments must enforce rate limits at a trusted reverse proxy/API gateway or use a shared limiter store.
- Audit events currently cover successful login, logout and admin account activation changes; they are not a complete forensic event stream.
- Audit rows should have a documented retention period and protected database backups. No automatic deletion policy is enabled by this package.
- No live MySQL migration, browser workflow, HTTPS deployment or penetration test was performed here.
- Do not deploy the development Flask server to production. Use a production WSGI server and HTTPS.
