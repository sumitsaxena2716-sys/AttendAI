from pathlib import Path
import ast

ROOT = Path(__file__).resolve().parents[1]


def _function_source(name):
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(source, node)


def test_login_loads_temporary_password_flag_and_redirects_first_login():
    login = _function_source("login")
    assert "must_change_password FROM users" in login
    assert 'session["must_change_password"] = bool(user.get("must_change_password", False))' in login
    assert 'redirect(url_for("account_change_password"))' in login


def test_temporary_password_users_are_blocked_from_workspace_until_changed():
    guard = _function_source("enforce_temporary_password_change")
    assert '"account_change_password"' in guard
    assert '"logout"' in guard
    assert 'redirect(url_for("account_change_password"))' in guard


def test_change_password_checks_current_password_and_updates_hash():
    route = _function_source("account_change_password")
    assert "check_password_hash" in route
    assert "generate_password_hash(new_password)" in route
    assert "must_change_password=FALSE" in route
    assert "new_password != confirm_password" in route
    assert "len(new_password) < 10" in route


def test_new_roster_import_accounts_require_first_login_password_change():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "role,must_change_password) VALUES(%s,%s,%s,'student',TRUE)" in source
    assert "role,must_change_password) VALUES(%s,%s,%s,'teacher',TRUE)" in source


def test_password_change_page_is_linked_for_all_authenticated_roles_and_has_csrf():
    template = (ROOT / "templates/base.html").read_text(encoding="utf-8")
    page = (ROOT / "templates/account/change_password.html").read_text(encoding="utf-8")
    assert "url_for('account_change_password')" in template
    assert 'name="csrf_token"' in page
    assert 'name="current_password"' in page
    assert 'name="new_password"' in page
    assert 'name="confirm_password"' in page


def test_migration_preserves_existing_users_by_default():
    migration = (ROOT / "database/migrations/005_temporary_password_enforcement.sql").read_text(encoding="utf-8")
    assert "must_change_password BOOLEAN NOT NULL DEFAULT FALSE" in migration
