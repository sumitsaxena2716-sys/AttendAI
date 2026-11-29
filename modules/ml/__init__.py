"""Transparent attendance analytics; not a substitute for academic-grade ML training."""


def attendance_insight(total: int, attended: int):
    total = max(0, int(total or 0))
    attended = max(0, min(total, int(attended or 0)))
    percentage = round(attended * 100 / total, 2) if total else None
    if percentage is None:
        return {"percentage": None, "risk_level": "unknown", "message": "Not enough attendance records yet."}
    if percentage < 60:
        level, message = "high", "Attendance is critically low. Regular attendance is recommended."
    elif percentage < 75:
        level, message = "medium", "Attendance is below the 75% target. Monitor upcoming classes."
    else:
        level, message = "low", "Attendance is currently at or above the 75% target."
    return {"percentage": percentage, "risk_level": level, "message": message}


def required_attendance(total: int, attended: int, target: float = 75.0):
    total, attended = max(0, int(total)), max(0, int(attended))
    if not 0 < target < 100:
        raise ValueError("Target must be between 0 and 100.")
    if total == 0:
        return 0
    needed = 0
    while (attended + needed) / (total + needed) * 100 < target:
        needed += 1
    return needed
