USE attendai_db;
-- Additive performance indexes only; no existing records or columns are removed.
CREATE INDEX idx_sessions_teacher_status ON attendance_sessions(teacher_id, session_status, session_date);
CREATE INDEX idx_sessions_expiry ON attendance_sessions(qr_expires_at, session_status);
CREATE INDEX idx_attendance_student_marked ON attendance_records(student_id, marked_at);
CREATE INDEX idx_attendance_session_status ON attendance_records(session_id, attendance_status);
CREATE INDEX idx_notifications_user_read ON notifications(user_id, is_read, created_at);
