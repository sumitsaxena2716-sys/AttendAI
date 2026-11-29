import json

from modules.security import write_audit_log


class FakeCursor:
    def __init__(self):
        self.calls = []

    def execute(self, query, params):
        self.calls.append((query, params))


def test_write_audit_log_records_metadata():
    cursor = FakeCursor()
    write_audit_log(
        cursor,
        actor_user_id=7,
        event_type="admin_api.create_student",
        resource_type="admin_api",
        resource_id="/api/admin/students",
        details={"method": "POST"},
    )
    assert len(cursor.calls) == 1
    query, params = cursor.calls[0]
    assert "INSERT INTO audit_logs" in query
    assert params[:4] == (7, "admin_api.create_student", "admin_api", "/api/admin/students")
    assert json.loads(params[4]) == {"method": "POST"}


def test_write_audit_log_rejects_empty_event_type():
    cursor = FakeCursor()
    try:
        write_audit_log(cursor, actor_user_id=1, event_type=" ")
    except ValueError as exc:
        assert "event_type" in str(exc)
    else:
        raise AssertionError("empty event type should be rejected")
    assert cursor.calls == []
