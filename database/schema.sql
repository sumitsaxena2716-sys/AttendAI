CREATE DATABASE IF NOT EXISTS attendai_db;

USE attendai_db;


-- =========================================
-- 1. USERS
-- =========================================

CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('student', 'teacher', 'admin') NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    must_change_password BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);


-- =========================================
-- 2. STUDENTS
-- =========================================

CREATE TABLE students (
    student_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    roll_number VARCHAR(30) NOT NULL UNIQUE,
    full_name VARCHAR(100) NOT NULL,
    course VARCHAR(100),
    semester INT,
    section VARCHAR(20),

    FOREIGN KEY (user_id)
        REFERENCES users(user_id)
        ON DELETE CASCADE
);


-- =========================================
-- 3. TEACHERS
-- =========================================

CREATE TABLE teachers (
    teacher_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    employee_id VARCHAR(30) NOT NULL UNIQUE,
    full_name VARCHAR(100) NOT NULL,
    department VARCHAR(100),

    FOREIGN KEY (user_id)
        REFERENCES users(user_id)
        ON DELETE CASCADE
);


-- =========================================
-- 4. SUBJECTS
-- =========================================

CREATE TABLE subjects (
    subject_id INT AUTO_INCREMENT PRIMARY KEY,
    subject_code VARCHAR(30) NOT NULL UNIQUE,
    subject_name VARCHAR(100) NOT NULL,
    credits INT DEFAULT 0
);


-- =========================================
-- 5. CLASS SECTIONS
-- =========================================

CREATE TABLE class_sections (
    class_id INT AUTO_INCREMENT PRIMARY KEY,
    class_name VARCHAR(100) NOT NULL,
    semester INT NOT NULL,
    section VARCHAR(20) NOT NULL,
    academic_year VARCHAR(20) NOT NULL,

    UNIQUE(class_name, semester, section, academic_year)
);


-- =========================================
-- 6. ENROLLMENTS
-- =========================================

CREATE TABLE enrollments (
    enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    subject_id INT NOT NULL,
    class_id INT NOT NULL,

    FOREIGN KEY (student_id)
        REFERENCES students(student_id)
        ON DELETE CASCADE,

    FOREIGN KEY (subject_id)
        REFERENCES subjects(subject_id)
        ON DELETE CASCADE,

    FOREIGN KEY (class_id)
        REFERENCES class_sections(class_id)
        ON DELETE CASCADE,

    UNIQUE(student_id, subject_id, class_id)
);


-- =========================================
-- 7. ATTENDANCE SESSIONS
-- =========================================

CREATE TABLE attendance_sessions (
    session_id INT AUTO_INCREMENT PRIMARY KEY,

    teacher_id INT NOT NULL,
    subject_id INT NOT NULL,
    class_id INT NOT NULL,

    session_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME,

    qr_token VARCHAR(255) NOT NULL UNIQUE,
    qr_expires_at DATETIME NOT NULL,

    session_status ENUM('active', 'completed', 'expired')
        DEFAULT 'active',

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (teacher_id)
        REFERENCES teachers(teacher_id),

    FOREIGN KEY (subject_id)
        REFERENCES subjects(subject_id),

    FOREIGN KEY (class_id)
        REFERENCES class_sections(class_id)
);


-- =========================================
-- 8. ATTENDANCE RECORDS
-- =========================================

CREATE TABLE attendance_records (
    attendance_id INT AUTO_INCREMENT PRIMARY KEY,

    session_id INT NOT NULL,
    student_id INT NOT NULL,

    attendance_status ENUM('present', 'late', 'absent', 'rejected', 'teacher_approved')
        NOT NULL,

    qr_verified BOOLEAN DEFAULT FALSE,
    face_verified BOOLEAN DEFAULT FALSE,

    face_confidence DECIMAL(5,2),

    marked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    verification_result ENUM('genuine', 'suspicious', 'rejected')
        DEFAULT 'genuine',

    FOREIGN KEY (session_id)
        REFERENCES attendance_sessions(session_id)
        ON DELETE CASCADE,

    FOREIGN KEY (student_id)
        REFERENCES students(student_id)
        ON DELETE CASCADE,

    UNIQUE(session_id, student_id)
);


-- =========================================
-- 9. FACE PROFILES
-- =========================================

CREATE TABLE face_profiles (
    face_id INT AUTO_INCREMENT PRIMARY KEY,

    student_id INT NOT NULL UNIQUE,

    face_embedding JSON,
    image_quality_score DECIMAL(5,2),

    is_verified BOOLEAN DEFAULT FALSE,

    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (student_id)
        REFERENCES students(student_id)
        ON DELETE CASCADE
);


-- =========================================
-- 10. ML PREDICTIONS
-- =========================================

CREATE TABLE ml_predictions (
    prediction_id INT AUTO_INCREMENT PRIMARY KEY,

    student_id INT NOT NULL,

    prediction_type ENUM(
        'attendance_prediction',
        'performance_prediction',
        'risk_score',
        'anomaly_detection'
    ) NOT NULL,

    prediction_value VARCHAR(255),
    probability DECIMAL(5,2),

    risk_level ENUM('low', 'medium', 'high'),

    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (student_id)
        REFERENCES students(student_id)
        ON DELETE CASCADE
);


-- =========================================
-- 11. TEACHER SUBJECT / CLASS ASSIGNMENTS
-- =========================================

CREATE TABLE IF NOT EXISTS teacher_subject_assignments (
    assignment_id INT AUTO_INCREMENT PRIMARY KEY,
    teacher_id INT NOT NULL,
    subject_id INT NOT NULL,
    class_id INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_teacher_subject_class UNIQUE (teacher_id, subject_id, class_id),
    FOREIGN KEY (teacher_id) REFERENCES teachers(teacher_id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(subject_id) ON DELETE CASCADE,
    FOREIGN KEY (class_id) REFERENCES class_sections(class_id) ON DELETE CASCADE
);


-- =========================================
-- 12. NOTIFICATIONS
-- =========================================

CREATE TABLE notifications (
    notification_id INT AUTO_INCREMENT PRIMARY KEY,

    user_id INT NOT NULL,

    title VARCHAR(150) NOT NULL,
    message TEXT NOT NULL,

    notification_type ENUM(
        'attendance',
        'warning',
        'ai_insight',
        'system'
    ) DEFAULT 'system',

    is_read BOOLEAN DEFAULT FALSE,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (user_id)
        REFERENCES users(user_id)
        ON DELETE CASCADE
);