# Installation and Troubleshooting

## Common setup issues

### MySQL connection refused
- Confirm the MySQL service is running.
- Verify `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD` and `MYSQL_DATABASE` in `.env`.
- Confirm the database user has privileges on the AttendAI database.

### `SECRET_KEY` startup error
- Set a random secret of at least 32 characters in `.env`.
- Do not use the sample placeholder in production.

### Face recognition / dlib installation fails on Windows
- Use a supported Python version and a compatible wheel/toolchain.
- Install Microsoft C++ Build Tools if a source build is required.
- The rest of the web application can be developed/tested separately, but face endpoints require the face dependencies.

### Camera does not start
- Use localhost or HTTPS; browsers restrict camera access on insecure remote origins.
- Grant camera permission in the browser.
- Close other applications using the camera.
- Camera capture failure must not close an attendance session or mark anyone absent.

### CSRF error
- Load or refresh the form page to obtain a current CSRF token.
- Ensure every POST form includes the hidden `csrf_token` field or sends the `X-CSRF-Token` header.

### Migration errors
- Back up the database first.
- Check which migrations have already been applied before rerunning.
- Do not import the fresh-install schema into a populated database without reviewing it.

## Production deployment

Use HTTPS and a production WSGI server (for example Gunicorn on supported deployment platforms). Set `SESSION_COOKIE_SECURE=true`, disable debug mode, restrict database/network access, protect backups and configure shared rate limiting for multi-worker deployments.
