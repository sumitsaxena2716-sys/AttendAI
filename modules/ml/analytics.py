"""Explainable attendance analytics helpers.

These are descriptive/rule-based analytics, not a trained predictive model.
All functions are pure Python and accept database rows already fetched by the caller.
"""
from collections import defaultdict
from datetime import date, datetime
from statistics import mean, pstdev


def attendance_rate(present: int, total: int):
    total = max(0, int(total or 0))
    present = max(0, min(total, int(present or 0)))
    return round((present * 100.0 / total), 2) if total else None


def monthly_trend(rows):
    """Aggregate rows with month (YYYY-MM), total, present fields in chronological order."""
    grouped = defaultdict(lambda: {"total": 0, "present": 0})
    for row in rows or []:
        month = str(row.get("month", ""))
        if len(month) != 7 or month[4] != "-":
            continue
        total = max(0, int(row.get("total", 0) or 0))
        present = max(0, min(total, int(row.get("present", 0) or 0)))
        grouped[month]["total"] += total
        grouped[month]["present"] += present
    return [
        {"month": month, "total": values["total"], "present": values["present"],
         "rate": attendance_rate(values["present"], values["total"])}
        for month, values in sorted(grouped.items())
    ]


def subject_summary(rows):
    """Return per-subject counts and rates from grouped DB rows."""
    result = []
    for row in rows or []:
        total = max(0, int(row.get("total", 0) or 0))
        present = max(0, min(total, int(row.get("present", 0) or 0)))
        result.append({"subject_id": row.get("subject_id"),
                       "subject_name": row.get("subject_name", ""),
                       "total": total, "present": present,
                       "absent": max(0, total - present),
                       "rate": attendance_rate(present, total)})
    return result


def attendance_risk(total: int, attended: int, target: float = 75.0, minimum_records: int = 5):
    """Explainable threshold risk; deliberately not represented as ML prediction."""
    total = max(0, int(total or 0))
    attended = max(0, min(total, int(attended or 0)))
    if not 0 < float(target) < 100:
        raise ValueError("target must be between 0 and 100")
    if total < minimum_records:
        return {"risk_level": "insufficient_data", "rate": attendance_rate(attended, total),
                "message": f"At least {minimum_records} records are needed for a risk classification.",
                "basis": "minimum_record_threshold"}
    rate = attendance_rate(attended, total)
    if rate < target - 10:
        level, message = "high", "Attendance is substantially below the configured target."
    elif rate < target:
        level, message = "medium", "Attendance is below the configured target."
    else:
        level, message = "low", "Attendance is at or above the configured target."
    return {"risk_level": level, "rate": rate, "message": message,
            "basis": f"attendance_rate_threshold_{target:g}_percent"}


def detect_attendance_anomalies(rows, minimum_samples: int = 5):
    """Flag unusual late/rejected patterns using simple transparent rules.

    Expected row keys: student_id, total, late, rejected. This flags for review;
    it never changes attendance records or accuses a student of misconduct.
    """
    findings = []
    for row in rows or []:
        total = max(0, int(row.get("total", 0) or 0))
        if total < minimum_samples:
            continue
        late = max(0, min(total, int(row.get("late", 0) or 0)))
        rejected = max(0, int(row.get("rejected", 0) or 0))
        reasons = []
        if late / total >= 0.5:
            reasons.append("late_rate_at_least_50_percent")
        if rejected >= 3:
            reasons.append("three_or_more_rejected_attempts")
        if reasons:
            findings.append({"student_id": row.get("student_id"), "total": total,
                             "late": late, "rejected": rejected,
                             "reasons": reasons, "review_required": True})
    return findings
