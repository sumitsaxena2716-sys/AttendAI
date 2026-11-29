# AttendAI Security Review — Phase 1

## Controls present / remediated

- No hardcoded Flask signing key or test fallback. `SECRET_KEY` must be explicitly configured and contain at least 32 characters in every mode, including tests; startup fails otherwise.
- MySQL credentials are environment-driven; database errors do not disclose credentials.
- Session-bound CSRF validation is enforced for POST requests.
- Logout is authenticated and POST-only.
- Server-side role guards protect role-specific routes.
- Parameterized SQL is used in inspected route queries.
- Werkzeug password hashes are used; inactive accounts cannot log in.
- Successful login rotates the session by clearing and rebuilding it.
- Security headers include CSP, frame denial, nosniff, referrer and permissions policies.
- Face uploads have byte, actual-format, dimension and decompression-bomb validation.
- Face embeddings are Fernet-encrypted; missing encryption key fails closed.
- Final face attendance submission rechecks class/subject enrollment.
- Database uniqueness prevents duplicate attendance for the same session/student pair.
- Login, face registration and face verification have a bounded single-process attempt limiter.
- XLSX parsing has compressed/uncompressed size, compression-ratio, workbook signature, row and column limits.

## Remaining risks / production blockers

- The in-process limiter is not shared across multiple workers/hosts and resets on restart. Use trusted gateway rate limiting or shared storage for production.
- No liveness or presentation-attack detection exists. Face match is not proof of live presence.
- Biometric consent, retention, deletion and access auditing require institutional/legal review.
- Password reset, verified email and MFA are not implemented.
- HTTPS/TLS and `SESSION_COOKIE_SECURE=true` are required for production.
- Live Flask HTTP tests, MySQL integration tests, camera tests, browser/mobile tests and dependency vulnerability scanning were not run in this packaging environment.
- Do not deploy publicly until the target environment verification is complete.

## Scope statement

This is a source-code security remediation and local automated test pass, not a formal penetration test, compliance certification, or claim of 100% security.
