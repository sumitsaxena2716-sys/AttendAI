# AttendAI ZIP 6 – AI/ML & Analytics Guide

## Scope

This package adds transparent, explainable attendance analytics helpers. It is an overlay for the existing AttendAI backend. It does not create a separate application and does not alter attendance records.

## Implemented

- Attendance rate calculation with safe zero-record handling.
- Monthly trend aggregation from actual database query rows.
- Subject-wise attendance summaries.
- Explainable attendance risk bands using a configurable target (default 75%) and minimum sample count (default 5 records).
- Rule-based anomaly review flags for high late rates and repeated rejected attempts.
- Parameterized, read-only SQL query reference for monthly trends, subject summaries, risk inputs and anomaly inputs.

## Important distinction: analytics vs machine learning

No trained predictive model is included. The existing data model does not establish a validated training target, feature set, or evaluation dataset. Risk bands and anomaly flags are transparent rules, not ML predictions. They are review aids only and must not automatically alter attendance or discipline students.

## Integration

1. Merge `modules/ml/analytics.py` into the existing `modules/ml/` package.
2. Keep the existing `modules/ml/__init__.py` functions (`attendance_insight` and `required_attendance`) intact.
3. Use the SQL in `database/analytics/analytics_queries.sql` with bound parameters in the Flask route/service layer.
4. Pass fetched rows to the relevant helper. Do not send raw student biometric data to analytics.
5. Expose student-specific results only to that student and authorized staff; apply role checks and teacher class/subject scope checks in routes.
6. Use `review_required` as a prompt for human review only. Never auto-mark absent or rejected based on anomaly output.

## Tests

Run from the project root:

```bash
python -m pytest -q tests/test_analytics.py
```

The tests use synthetic in-memory rows only; they do not claim production accuracy or database integration.

## Known limitations

- No live dashboard chart wiring is included in this phase; final integration belongs in ZIP 7.
- No live MySQL query execution was performed here.
- No predictive accuracy or model score is claimed.
- Anomaly thresholds are initial transparent heuristics and should be reviewed with institutional policy before operational use.


## Admin low-attendance watchlist integration

The admin dashboard now includes a read-only low-attendance watchlist. It calculates
attendance from each student's enrolled class/subject sessions, requires at least
five sessions before listing a student, and flags rates below 75%. It is a review
aid and does not change attendance records. Administrators can export the same
watchlist as a CSV from `/admin/reports/low-attendance.csv`. No database migration
is required.
