-- Additive enum expansion; existing attendance rows and values are preserved.
ALTER TABLE attendance_records
  MODIFY attendance_status ENUM('present','late','absent','rejected','teacher_approved') NOT NULL;
