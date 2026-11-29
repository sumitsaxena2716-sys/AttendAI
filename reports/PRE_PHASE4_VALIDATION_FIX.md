# Pre-Phase 4 validation and fixes

## Fixed / confirmed

1. **Jinja base layout:** `templates/base.html` now has one shared `content` block. Authenticated workspace and public-page wrappers remain conditional. All 24 HTML templates compile.
2. **Teacher dashboard endpoint:** `/teacher/dashboard` is present in `app.py` and protected by `login_required("teacher")`. The route returns 404 when the logged-in teacher has no matching row in `teachers`; the roster import flow below now supports linking an existing teacher login to create that missing profile.
3. **Teacher roster format:** Repeated employee IDs/emails are allowed across different subject/class rows when teacher identity details remain consistent. Conflicting identity details, one email assigned to multiple employee IDs, and duplicate subject/class assignments are rejected.
4. **Existing teacher login linking:** During admin roster import, an exact-email match can be linked only when the existing account has `role='teacher'` and has no teacher profile yet. Student/admin accounts and already-linked teacher accounts are not reassigned. New accounts still receive randomly generated temporary passwords.
5. **Demo workbook:** The included `teacher.xlsx` contains 5 rows and validates successfully, including repeated rows for TCH001 and TCH003.

## Validation run in this build

- Pytest: **99 passed, 0 failed**.
- Python `compileall`: passed.
- Jinja compilation: **24 templates passed**.
- JavaScript `node --check`: passed for all files under `static/js/`.
- Demo teacher workbook validation: **5 valid rows, 0 errors**.
- ZIP archive integrity: checked after packaging.

## Not verified here

- Live MySQL import and teacher login/profile linking against the user's local database.
- Live browser navigation and visual/device testing.
- QR camera/hardware workflow and deployment-level security review.

Before Phase 4, run the updated project locally, import the demo roster (use the actual existing teacher login email only for the intended row), then verify teacher login and `/teacher/dashboard`. Do not import demo rows into a real institutional database without replacing demo details with authorized records.
