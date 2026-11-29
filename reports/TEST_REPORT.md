# AttendAI — Latest QA Test Report

Environment: Python 3.13, pytest, Jinja2, Node.js, Pillow, openpyxl and cryptography available. Flask, MySQL Connector, `face_recognition`/`dlib`, and a live MySQL service were unavailable.

## Executed

- `python -m pytest -q`: **93 passed, 0 failed**, including regression checks that `SECRET_KEY` is mandatory in all modes and no test fallback remains.
- `python -m compileall -q app.py config.py modules tests`: passed.
- `node --check static/js/main.js`: passed.
- `node --check static/js/scan_qr.js`: passed.
- `node --check static/js/admin_dashboard.js`: passed.
- `node --check static/js/admin_backfill.js`: passed.
- `node --check static/js/admin_backfill.js`: passed.
- Jinja parse for all templates: passed.
- Template `url_for()` route-reference audit: passed.
- Local static asset reference audit: passed.
- All 11 POST forms checked for CSRF tokens; none missing.
- No inline executable `<script>` blocks found in templates.

## Not executed / blocked

- Flask test-client / live HTTP route tests: Flask is not installed in this environment; network package installation is unavailable.
- MySQL schema/migration execution, query integration, transaction and concurrency tests: MySQL Connector and service unavailable.
- Native face-recognition inference: `face_recognition`/`dlib` unavailable.
- Desktop/tablet/Android browser, camera and end-to-end QR workflows: require target device/browser.
- Dependency CVE scan and penetration testing: not run.

Passing automated tests represent the tests actually executed. They do not imply that blocked integration or production tests passed. See root `BUG_FIX_REPORT.md` for per-finding statuses and remaining manual checks.

- Historical backfill route/template regression checks: passed, including explicit roster selection and rejection of current-enrollment inference. Live MySQL transaction behavior remains unverified in this environment.
