import pytest
from modules.ml.analytics import (attendance_rate, monthly_trend, subject_summary,
                                  attendance_risk, detect_attendance_anomalies)


def test_attendance_rate_handles_empty_and_bounds():
    assert attendance_rate(3, 4) == 75.0
    assert attendance_rate(9, 4) == 100.0
    assert attendance_rate(0, 0) is None


def test_monthly_trend_sorts_and_combines_duplicate_months():
    result = monthly_trend([
        {"month": "2026-02", "total": 4, "present": 3},
        {"month": "2026-01", "total": 2, "present": 1},
        {"month": "2026-02", "total": 2, "present": 2},
        {"month": "bad", "total": 99, "present": 99},
    ])
    assert [r["month"] for r in result] == ["2026-01", "2026-02"]
    assert result[1]["total"] == 6 and result[1]["rate"] == pytest.approx(83.33, abs=0.01)


def test_subject_summary_uses_present_and_late_as_attended_input():
    result = subject_summary([{"subject_id": 2, "subject_name": "DBMS", "total": 10, "present": 7}])
    assert result[0]["absent"] == 3 and result[0]["rate"] == 70.0


def test_risk_classification_requires_minimum_data_and_explains_basis():
    assert attendance_risk(3, 1)["risk_level"] == "insufficient_data"
    result = attendance_risk(10, 5)
    assert result["risk_level"] == "high"
    assert "75" in result["basis"]


def test_risk_rejects_invalid_target():
    with pytest.raises(ValueError):
        attendance_risk(10, 8, target=100)


def test_anomaly_flags_are_review_only_and_require_sample_size():
    result = detect_attendance_anomalies([
        {"student_id": 1, "total": 4, "late": 4, "rejected": 4},
        {"student_id": 2, "total": 8, "late": 5, "rejected": 3},
    ])
    assert len(result) == 1 and result[0]["student_id"] == 2
    assert result[0]["review_required"] is True
