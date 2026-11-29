from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_qr_page_uses_external_scripts_only():
    template = (ROOT / "templates/student/scan_qr.html").read_text(encoding="utf-8")
    assert "static', filename='js/scan_qr.js'" in template
    assert "<script>" not in template
    assert "data-verify-url=" in template
    assert "data-direct-submit=\"true\"" in template


def test_qr_script_handles_direct_submit_and_scan_post():
    script = (ROOT / "static/js/scan_qr.js").read_text(encoding="utf-8")
    assert "submitDirectQrForm" in script
    assert "form.requestSubmit()" in script
    assert "Html5QrcodeScanner" in script
    assert 'csrf_token' in script
    assert 'qr_token' in script


def test_csp_allows_google_fonts_but_keeps_scripts_non_inline():
    app_source = (ROOT / "app.py").read_text(encoding="utf-8")
    csp = next(line for line in app_source.splitlines() if "Content-Security-Policy" in line)
    assert "https://fonts.googleapis.com" in csp
    assert "https://fonts.gstatic.com" in csp
    assert "script-src 'self'" in csp
    assert "'unsafe-inline'" not in csp.split("script-src", 1)[1].split(";", 1)[0]
