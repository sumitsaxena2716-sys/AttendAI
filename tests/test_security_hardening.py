import io
import sys
import zipfile
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.security import FixedWindowLimiter, validate_xlsx_upload


def make_xlsx_bytes():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
    return out.getvalue()


class Upload:
    def __init__(self, data, filename="roster.xlsx"):
        self.stream = io.BytesIO(data)
        self.filename = filename


def upload(data, filename="roster.xlsx"):
    return Upload(data, filename)


def test_valid_xlsx_structure_accepted():
    assert validate_xlsx_upload(upload(make_xlsx_bytes())) is True


def test_fake_xlsx_extension_rejected():
    try:
        validate_xlsx_upload(upload(b"not a zip workbook"))
    except ValueError as exc:
        assert "valid XLSX" in str(exc)
    else:
        raise AssertionError("fake XLSX should be rejected")


def test_missing_workbook_parts_rejected():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("random.txt", "hello")
    try:
        validate_xlsx_upload(upload(out.getvalue()))
    except ValueError:
        pass
    else:
        raise AssertionError("non-workbook ZIP should be rejected")


def test_oversized_upload_rejected():
    try:
        validate_xlsx_upload(upload(b"x" * 1024), max_bytes=100)
    except ValueError as exc:
        assert "5 MB" in str(exc)
    else:
        raise AssertionError("oversized upload should be rejected")


def test_limiter_blocks_after_limit_and_resets():
    limiter = FixedWindowLimiter(limit=2, window_seconds=60)
    assert limiter.allow("login", "127.0.0.1", "a", now=0)
    assert limiter.allow("login", "127.0.0.1", "a", now=1)
    assert not limiter.allow("login", "127.0.0.1", "a", now=2)
    limiter.reset("login", "127.0.0.1", "a")
    assert limiter.allow("login", "127.0.0.1", "a", now=3)


def test_limiter_separates_identities():
    limiter = FixedWindowLimiter(limit=1, window_seconds=60)
    assert limiter.allow("login", "127.0.0.1", "a", now=0)
    assert limiter.allow("login", "127.0.0.1", "b", now=0)


def test_xlsx_rejects_excessive_uncompressed_size():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/large.xml", "A" * 2048)

    try:
        validate_xlsx_upload(upload(out.getvalue()), max_uncompressed_bytes=1024)
    except ValueError as exc:
        assert "uncompressed" in str(exc).lower()
    else:
        raise AssertionError("excessive uncompressed XLSX should be rejected")


def test_xlsx_rejects_too_many_zip_entries():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        for index in range(5):
            zf.writestr(f"xl/extra_{index}.xml", "<data/>")

    try:
        validate_xlsx_upload(upload(out.getvalue()), max_entries=4)
    except ValueError as exc:
        assert "entries" in str(exc).lower()
    else:
        raise AssertionError("excessive ZIP entries should be rejected")


@pytest.mark.parametrize(
    ("limit", "window_seconds", "max_keys"),
    [
        (0, 60, 100),
        (-1, 60, 100),
        (5, 0, 100),
        (5, -10, 100),
        (5, 60, 0),
        (5, 60, -1),
    ],
)
def test_limiter_rejects_invalid_configuration(
    limit, window_seconds, max_keys
):
    with pytest.raises(ValueError):
        FixedWindowLimiter(
            limit=limit,
            window_seconds=window_seconds,
            max_keys=max_keys,
        )

