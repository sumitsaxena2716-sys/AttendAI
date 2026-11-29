from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]


def test_admin_user_directory_supports_search_role_and_status_filters():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    route = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "admin_users"
    )
    code = ast.get_source_segment(source, route)
    assert 'request.args.get("q"' in code
    assert 'request.args.get("role"' in code
    assert 'request.args.get("status"' in code
    assert "allowed_roles" in code
    assert "allowed_statuses" in code
    assert "CAST(user_id AS CHAR) LIKE %s OR username LIKE %s OR email LIKE %s" in code
    assert 'conditions.append("role = %s")' in code
    assert 'conditions.append("is_active = %s")' in code
    assert "tuple(params)" in code


def test_admin_user_template_exposes_filter_controls_and_reset():
    template = (ROOT / "templates/admin/users.html").read_text(encoding="utf-8")
    assert 'name="q"' in template
    assert 'name="role"' in template
    assert 'name="status"' in template
    assert 'value="student"' in template
    assert 'value="teacher"' in template
    assert 'value="admin"' in template
    assert 'url_for(\'admin_users\')' in template
    assert "No users match the selected filters." in template
