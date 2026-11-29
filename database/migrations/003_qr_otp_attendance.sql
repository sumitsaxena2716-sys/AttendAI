-- AttendAI ZIP 2: QR/OTP attendance support.
-- Idempotent additive migration; existing attendance rows are preserved.
USE attendai_db;

SET @attendai_has_method = (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'attendance_records'
      AND COLUMN_NAME = 'attendance_method'
);
SET @attendai_method_ddl = IF(
    @attendai_has_method = 0,
    "ALTER TABLE attendance_records
       ADD COLUMN attendance_method
       ENUM('qr','face','otp','manual') NOT NULL DEFAULT 'qr'
       AFTER face_confidence",
    'SELECT 1'
);
PREPARE attendai_method_stmt FROM @attendai_method_ddl;
EXECUTE attendai_method_stmt;
DEALLOCATE PREPARE attendai_method_stmt;

CREATE TABLE IF NOT EXISTS attendance_otps (
    otp_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    session_id INT NOT NULL,
    otp_hash VARCHAR(255) NOT NULL,
    expires_at DATETIME NOT NULL,
    created_by_teacher_id INT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_attendance_otps_session
        FOREIGN KEY (session_id) REFERENCES attendance_sessions(session_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_attendance_otps_teacher
        FOREIGN KEY (created_by_teacher_id) REFERENCES teachers(teacher_id),
    INDEX idx_attendance_otps_session_expiry (session_id, expires_at)
) ENGINE=InnoDB;

-- A class OTP is usable once by each enrolled student; failed attempts are
-- tracked per student so one student's mistakes cannot lock out the class.
CREATE TABLE IF NOT EXISTS attendance_otp_attempts (
    attempt_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    otp_id BIGINT NOT NULL,
    student_id INT NOT NULL,
    attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
    consumed_at DATETIME NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_otp_attempts_otp
        FOREIGN KEY (otp_id) REFERENCES attendance_otps(otp_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_otp_attempts_student
        FOREIGN KEY (student_id) REFERENCES students(student_id)
        ON DELETE CASCADE,
    CONSTRAINT uq_otp_student UNIQUE (otp_id, student_id),
    INDEX idx_otp_attempts_student (student_id, created_at)
) ENGINE=InnoDB;
