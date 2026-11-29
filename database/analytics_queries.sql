-- ZIP 6 read-only analytics query reference.
-- Use parameterized values from the application; never concatenate user input.

-- 1) Monthly attendance trend (for a date range)
SELECT DATE_FORMAT(ats.session_date, '%Y-%m') AS month_key,
       COUNT(ar.attendance_id) AS total_records,
       COALESCE(SUM(ar.attendance_status IN ('present','late')), 0) AS present_records
FROM attendance_sessions ats
LEFT JOIN attendance_records ar ON ar.session_id = ats.session_id
WHERE ats.session_date >= %s AND ats.session_date < %s
GROUP BY DATE_FORMAT(ats.session_date, '%Y-%m')
ORDER BY month_key;

-- 2) Subject-wise summary for one student
SELECT sub.subject_id, sub.subject_name,
       COUNT(ar.attendance_id) AS total_records,
       COALESCE(SUM(ar.attendance_status IN ('present','late')), 0) AS present_records
FROM enrollments e
JOIN subjects sub ON sub.subject_id = e.subject_id
LEFT JOIN attendance_sessions ats
  ON ats.subject_id = e.subject_id AND ats.class_id = e.class_id
LEFT JOIN attendance_records ar
  ON ar.session_id = ats.session_id AND ar.student_id = e.student_id
WHERE e.student_id = %s
GROUP BY sub.subject_id, sub.subject_name
ORDER BY sub.subject_name;

-- 3) Student risk inputs (counts only; pass rows to attendance_risk())
SELECT s.student_id, COUNT(ar.attendance_id) AS total_records,
       COALESCE(SUM(ar.attendance_status IN ('present','late')), 0) AS attended_records
FROM students s
LEFT JOIN attendance_records ar ON ar.student_id = s.student_id
GROUP BY s.student_id;

-- 4) Rule-based anomaly review inputs (no automatic record mutation)
SELECT s.student_id, COUNT(ar.attendance_id) AS total,
       COALESCE(SUM(ar.attendance_status='late'),0) AS late,
       COALESCE(SUM(ar.attendance_status='rejected'),0) AS rejected
FROM students s
LEFT JOIN attendance_records ar ON ar.student_id = s.student_id
GROUP BY s.student_id;
