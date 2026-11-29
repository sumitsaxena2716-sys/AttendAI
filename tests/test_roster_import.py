from io import BytesIO
from openpyxl import Workbook
from modules.roster_import import read_excel_rows, validate_teacher_rows, validate_student_rows


def make_xlsx(headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    stream.filename = "roster.xlsx"
    return stream


def test_teacher_roster_validates_required_fields():
    headers = ["employee_id","teacher_name","email","department","subject_code","subject_name",
               "class_name","semester","section","academic_year"]
    upload = make_xlsx(headers, [["T01","Teacher One","t1@example.edu","CS","CS01","Python",
                                  "BCA","5","A","2026-27"]])
    parsed = read_excel_rows(upload)
    rows, errors = validate_teacher_rows(parsed)
    assert not errors
    assert len(rows) == 1
    assert rows[0]["semester"] == 5


def test_student_roster_requires_assigned_semester_and_section():
    headers = ["roll_number","full_name","email","course","semester","section"]
    upload = make_xlsx(headers, [["R01","Student One","s1@example.edu","BCA","5","A"]])
    parsed = read_excel_rows(upload)
    assignment = {"semester": 5, "section": "A"}
    rows, errors = validate_student_rows(parsed, assignment)
    assert not errors
    assert rows[0]["roll_number"] == "R01"


def test_student_roster_rejects_wrong_section():
    headers = ["roll_number","full_name","email","course","semester","section"]
    upload = make_xlsx(headers, [["R01","Student One","s1@example.edu","BCA","5","B"]])
    parsed = read_excel_rows(upload)
    rows, errors = validate_student_rows(parsed, {"semester": 5, "section": "A"})
    assert not rows
    assert any("does not match" in error for error in errors)


def test_duplicate_student_emails_are_rejected():
    headers = ["roll_number","full_name","email","course","semester","section"]
    upload = make_xlsx(headers, [
        ["R01","Student One","same@example.edu","BCA","5","A"],
        ["R02","Student Two","same@example.edu","BCA","5","A"],
    ])
    parsed = read_excel_rows(upload)
    rows, errors = validate_student_rows(parsed, {"semester": 5, "section": "A"})
    assert not rows
    assert any("Duplicate student emails" in error for error in errors)


def test_teacher_can_repeat_for_multiple_subject_rows():
    headers = ["employee_id","teacher_name","email","department","subject_code","subject_name",
               "class_name","semester","section","academic_year"]
    upload = make_xlsx(headers, [
        ["TCH001","Rahul Sharma","rahul@example.com","Computer Science","CS101","Python","BCA AI & DS",5,"A","2026-27"],
        ["TCH001","Rahul Sharma","rahul@example.com","Computer Science","CS102","Machine Learning","BCA AI & DS",5,"A","2026-27"],
    ])
    rows, errors = validate_teacher_rows(read_excel_rows(upload))
    assert not errors
    assert len(rows) == 2


def test_teacher_roster_rejects_conflicting_identity_for_same_employee_id():
    headers = ["employee_id","teacher_name","email","department","subject_code","subject_name",
               "class_name","semester","section","academic_year"]
    upload = make_xlsx(headers, [
        ["TCH001","Rahul Sharma","rahul@example.com","Computer Science","CS101","Python","BCA",5,"A","2026-27"],
        ["TCH001","Different Name","rahul@example.com","Computer Science","CS102","ML","BCA",5,"A","2026-27"],
    ])
    rows, errors = validate_teacher_rows(read_excel_rows(upload))
    assert not rows
    assert any("conflicting teacher details" in error for error in errors)


def test_teacher_roster_rejects_email_reused_for_different_employee_ids():
    headers = ["employee_id","teacher_name","email","department","subject_code","subject_name",
               "class_name","semester","section","academic_year"]
    upload = make_xlsx(headers, [
        ["TCH001","Rahul Sharma","same@example.com","Computer Science","CS101","Python","BCA",5,"A","2026-27"],
        ["TCH002","Priya Verma","same@example.com","Computer Science","CS102","ML","BCA",5,"A","2026-27"],
    ])
    rows, errors = validate_teacher_rows(read_excel_rows(upload))
    assert not rows
    assert any("assigned to multiple employee IDs" in error for error in errors)


def test_teacher_roster_rejects_duplicate_subject_class_assignment():
    headers = ["employee_id","teacher_name","email","department","subject_code","subject_name",
               "class_name","semester","section","academic_year"]
    row = ["TCH001","Rahul Sharma","rahul@example.com","Computer Science","CS101","Python","BCA",5,"A","2026-27"]
    upload = make_xlsx(headers, [row, row])
    rows, errors = validate_teacher_rows(read_excel_rows(upload))
    assert not rows
    assert any("duplicate subject/class assignment" in error for error in errors)
