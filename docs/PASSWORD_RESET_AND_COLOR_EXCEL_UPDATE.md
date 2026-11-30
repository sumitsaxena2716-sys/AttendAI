# AttendAI password assistance and color-coded attendance update

## Password assistance
- Admin User Management now includes a Reset password action for active accounts (not the signed-in admin's own account).
- Teachers can reset passwords only for students enrolled in a subject/class pair explicitly assigned to that teacher.
- Reset generates a cryptographically random temporary password, stores only a Werkzeug password hash, sets `must_change_password=TRUE`, and displays the temporary password once.
- The account holder must change the temporary password at next login.
- Password hashes cannot be reversed to reveal existing passwords. There is intentionally no plaintext password viewing feature.
- Reset actions are audit logged. Passwords are never written to logs.

## Color-coded Excel
Teacher Attendance Reports now has a Download Color-Coded Excel button.
- Present: green
- Late: yellow
- Absent: red
- Rejected: blue
- Unmarked: grey
The workbook includes filters, frozen header row, readable column widths, and a legend sheet.

## Data safety
No database schema migration is required. Existing password hashes are replaced only when a reset is explicitly requested. Existing attendance rows are read-only during export.

## Verification
All Python files parse successfully. Automated test suite: 162 passed.
Live MySQL/browser end-to-end verification was not possible in this build environment; run the project locally and verify with a test student account before institutional use.
