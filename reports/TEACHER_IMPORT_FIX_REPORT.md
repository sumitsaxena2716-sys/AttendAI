# Teacher roster import fix

## Issue found
The teacher roster format intentionally repeats a teacher's identity across multiple subject rows. The previous validator rejected repeated employee IDs and emails, so a normal multi-subject roster (for example, TCH001 on CS101 and CS102) could not be imported.

## Changes
- Teacher validation now allows repeated employee IDs and emails when teacher name, email, and department remain consistent.
- The validator rejects one email being assigned to multiple employee IDs, conflicting identity details for one employee ID, and duplicate subject/class assignments.
- Import now caches a teacher profile while processing multiple rows, then adds each subject/class assignment without attempting to recreate the teacher.
- Import can attach an existing `role='teacher'` login to a new teacher profile when the Excel email exactly matches and that login has no teacher profile yet. This fixes the existing `teacher1` account's missing-profile case when its email is used for TCH001.
- Student/admin accounts and already-linked teacher accounts are never silently reassigned.
- All import database changes remain in one transaction; any error rolls back the full import.
- Admin import page and downloadable workbook explain repeated rows and existing-account email matching.

## Importing the supplied demo roster
1. Open Admin > User management.
2. In `teacher.xlsx`, replace `rahul@example.com` on both TCH001 rows with `teacher@attendai.com` to link the existing `teacher1` login.
3. Keep Priya/Amit emails unique and unused by other accounts, or replace them with the desired demo emails.
4. Upload the workbook. New teacher logins receive random temporary passwords displayed once after successful import; save them securely.
5. Sign out and test the teacher account(s).

## Validation run
- Pytest: 99 passed.
- Python compileall: passed.
- Jinja template compilation: passed.
- JavaScript syntax checks: passed.
- ZIP archive integrity: checked when packaging.

A live MySQL import and browser workflow were not run in this environment. Run the import against the user's local database and verify the teacher dashboard there.
