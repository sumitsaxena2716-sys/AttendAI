# ZIP 7 Integration Manifest

This package is the consolidated application tree. It is assembled from the coordinated phase sources as follows:

- ZIP 1: Core Flask backend, database schema/migrations 001–002, tests and base UI.
- ZIP 2: QR/OTP routes, attendance engine, OTP helper, migration 003 and tests.
- ZIP 3: Face module, face registration/verification, templates/static assets and tests.
- ZIP 4: Responsive UI overlays, styles, JavaScript and UI tests.
- ZIP 5: Hardened application/config/security module, migration 004, security tests and guide.
- ZIP 6: Analytics helper module, SQL reference, analytics tests and guide.

Merge precedence: ZIP 5 `app.py`, `config.py` and `modules/security.py` are the security-hardened versions. ZIP 4 template/static files overlay the previous UI. ZIP 6 adds `modules/ml/analytics.py` while preserving the original `modules/ml/__init__.py` public functions.

The source phase ZIPs remain separate and should be retained as historical overlays/backups. This ZIP 7 is the single consolidated working copy.
