"""Safe Excel roster parsing and validation for AttendAI."""
from openpyxl import load_workbook
from zipfile import ZipFile, BadZipFile

MAX_ROWS = 500
MAX_COLUMNS = 20
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100
TEACHER_HEADERS = {"employee_id","teacher_name","email","department","subject_code","subject_name",
                   "class_name","semester","section","academic_year"}
STUDENT_HEADERS = {"roll_number","full_name","email","course","semester","section"}


def read_excel_rows(upload):
    filename = (upload.filename or "")
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Only .xlsx Excel files are supported.")
    raw = upload.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Excel file is too large. Maximum size is 2 MB.")
    if not raw:
        raise ValueError("The uploaded Excel file is empty.")
    import io
    try:
        # XLSX is a ZIP container. Bound decompressed size and suspicious
        # compression ratios before openpyxl parses untrusted workbook XML.
        with ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            uncompressed = sum(item.file_size for item in members)
            if uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Excel workbook expands beyond the 20 MB safety limit.")
            if any(item.file_size > 0 and
                   item.file_size / max(item.compress_size, 1) > MAX_COMPRESSION_RATIO
                   for item in members):
                raise ValueError("Excel workbook has an unsafe compression ratio.")
            if not any(item.filename == "xl/workbook.xml" for item in members):
                raise ValueError("The uploaded file is not a valid .xlsx workbook.")
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.active
        iterator = ws.iter_rows(values_only=True)
        header_row = next(iterator, None)
        if not header_row or len(header_row) > MAX_COLUMNS:
            raise ValueError("Excel header row is missing or contains too many columns.")
        headers = [str(x).strip().lower() if x is not None else "" for x in header_row]
        if len(set(headers)) != len(headers):
            raise ValueError("Excel file contains duplicate column names.")
        records=[]
        for number, values in enumerate(iterator, start=2):
            if number > MAX_ROWS + 1:
                raise ValueError(f"Excel file exceeds the {MAX_ROWS}-row import limit.")
            if not any(v is not None and str(v).strip() for v in values):
                continue
            records.append({h: (values[i] if i < len(values) else None) for i,h in enumerate(headers) if h})
        wb.close()
        return {"headers":headers,"records":records}
    except ValueError:
        raise
    except (BadZipFile, OSError) as exc:
        raise ValueError("The uploaded Excel file is corrupted or invalid.") from exc
    except Exception as exc:
        raise ValueError("Could not read this Excel file. Use the AttendAI template.") from exc


def _text(value):
    return str(value).strip() if value is not None else ""


def _email(value):
    value=_text(value).lower()
    return value if len(value)<=100 and "@" in value and "." in value.rsplit("@",1)[-1] else ""


def _duplicates(values):
    seen=set(); duplicates=set()
    for value in values:
        if value in seen: duplicates.add(value)
        seen.add(value)
    return duplicates


def validate_teacher_rows(parsed):
    headers=set(parsed["headers"])
    missing=sorted(TEACHER_HEADERS-headers)
    if missing: return [],[f"Missing required columns: {', '.join(missing)}"]
    valid=[]; errors=[]
    employee_identity={}; email_employee={}; assignment_keys=set()
    for idx,row in enumerate(parsed["records"],start=2):
        item={k:_text(row.get(k)) for k in TEACHER_HEADERS}
        item["email"]=_email(row.get("email"))
        try: item["semester"]=int(row.get("semester"))
        except (ValueError,TypeError): item["semester"]=0
        if not all(item[k] for k in ("employee_id","teacher_name","department","subject_code","subject_name","class_name","section","academic_year")) or not item["email"] or not 1<=item["semester"]<=12:
            errors.append(f"Row {idx}: required field missing or invalid (check email and semester)."); continue

        identity=(item["teacher_name"].casefold(), item["email"], item["department"].casefold())
        previous=employee_identity.get(item["employee_id"])
        if previous is not None and previous != identity:
            errors.append(f"Row {idx}: employee ID {item['employee_id']} has conflicting teacher details."); continue
        other_employee=email_employee.get(item["email"])
        if other_employee is not None and other_employee != item["employee_id"]:
            errors.append(f"Row {idx}: email {item['email']} is assigned to multiple employee IDs."); continue

        assignment=(item["employee_id"],item["subject_code"].casefold(),item["class_name"].casefold(),item["semester"],item["section"].casefold(),item["academic_year"])
        if assignment in assignment_keys:
            errors.append(f"Row {idx}: duplicate subject/class assignment for employee ID {item['employee_id']}."); continue
        employee_identity[item["employee_id"]]=identity
        email_employee[item["email"]]=item["employee_id"]
        assignment_keys.add(assignment)
        valid.append(item)
    if errors: return [],errors
    return valid,[]


def validate_student_rows(parsed, assignment):
    headers=set(parsed["headers"])
    missing=sorted(STUDENT_HEADERS-headers)
    if missing: return [],[f"Missing required columns: {', '.join(missing)}"]
    valid=[]; errors=[]; rolls=[]; emails=[]
    for idx,row in enumerate(parsed["records"],start=2):
        item={k:_text(row.get(k)) for k in STUDENT_HEADERS}
        item["email"]=_email(row.get("email"))
        try: item["semester"]=int(row.get("semester"))
        except (ValueError,TypeError): item["semester"]=0
        if not all(item[k] for k in ("roll_number","full_name","course","section")) or not item["email"] or item["semester"]<1:
            errors.append(f"Row {idx}: required field missing or invalid (check email and semester)."); continue
        if item["semester"] != int(assignment["semester"]) or item["section"].casefold()!=str(assignment["section"]).casefold():
            errors.append(f"Row {idx}: semester/section does not match the selected teacher class."); continue
        rolls.append(item["roll_number"]); emails.append(item["email"]); valid.append(item)
    if _duplicates(rolls): errors.append("Duplicate roll numbers found in Excel file.")
    if _duplicates(emails): errors.append("Duplicate student emails found in Excel file.")
    if errors: return [],errors
    return valid,[]
