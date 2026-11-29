AttendAI Frontend Package

Contents:
- templates/: Flask/Jinja pages for account, admin, errors, student, and teacher workflows.
- static/: CSS, JavaScript, and image assets.

Installation:
1. Extract this ZIP into the SAME project root as the AttendAI Backend ZIP.
2. Merge the templates/ and static/ directories; do not put this archive inside a backend/ subfolder.
3. Keep app.py, config.py, modules/, database/, and the existing local .env file in the project root.

The frontend is designed to work with the corresponding AttendAI backend package. Run the backend test suite and preflight check after combining the two packages.

ADMIN ACADEMIC MANAGEMENT
- Admin navigation now includes Academic management.
- Page: /admin/academic-management
- Supports listing and create/update forms for students, teachers, classes, subjects.
- Supports creating student enrollments and teacher-subject-class assignments.
- Uses static/js/admin_academic.js and static/css/admin_academic.css.
- Mutating API requests include the CSRF token obtained from /api/admin/csrf.
