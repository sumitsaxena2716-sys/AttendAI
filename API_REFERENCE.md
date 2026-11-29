# AttendAI Core Admin API (ZIP 1)

All endpoints below require an authenticated `admin` session. The existing Flask session cookie is required. All POST/PUT requests must include the session CSRF token in the `X-CSRF-Token` header (or `csrf_token` form field); obtain it from `GET /api/admin/csrf`. Requests and responses use JSON.

## Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/admin/csrf` | Get/create CSRF token for the current session |
| GET / POST | `/api/admin/students` | List or create a student and linked login account |
| PUT | `/api/admin/students/{student_id}` | Update student profile fields |
| GET / POST | `/api/admin/teachers` | List or create a teacher and linked login account |
| PUT | `/api/admin/teachers/{teacher_id}` | Update teacher profile fields |
| GET / POST | `/api/admin/classes` | List or create a class section |
| PUT | `/api/admin/classes/{class_id}` | Update class details |
| GET / POST | `/api/admin/subjects` | List or create a subject |
| PUT | `/api/admin/subjects/{subject_id}` | Update subject details |
| GET / POST | `/api/admin/teacher-assignments` | List or assign teachers to a subject/class |
| POST | `/api/admin/enrollments` | Enroll a student in a subject/class |

## Example: create student

```json
{
  "username": "student001",
  "email": "student001@example.edu",
  "password": "replace-with-a-strong-password",
  "roll_number": "BCA2027001",
  "full_name": "Student Name",
  "course": "BCA AI & DS",
  "semester": 5,
  "section": "A"
}
```

## Example: create teacher assignment

```json
{ "teacher_id": 1, "subject_id": 2, "class_id": 3 }
```

## Data safety

- Account creation writes the `users` row and role profile in one transaction.
- Passwords are stored using Werkzeug password hashing; plaintext passwords are never stored.
- SQL values are parameterized.
- Duplicate and foreign-key conflicts are rejected by MySQL constraints.
- This API intentionally has no hard-delete operation. Use account deactivation for access removal; preserve academic history.
- Database migrations are additive. Back up the database before applying schema changes.

## Notes

The API returns database-backed records, not placeholder data. The API is backend functionality; admin UI wiring is delivered in ZIP 4.
