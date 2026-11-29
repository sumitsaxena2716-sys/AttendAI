# ZIP 3 Test Report

## Automated checks

- `python -m compileall -q app.py config.py modules tests`: **passed**.
- `python -m pytest -q tests`: **120 passed in 1.14 seconds**.
- Face module tests exercise invalid upload, zero faces, multiple faces, non-finite encoding and malformed stored embedding shape with mocked recognition output.
- ZIP integrity: verified with Python `zipfile.testzip()`.

## Not performed

- Live MySQL migration/integration: ZIP 3 adds no schema migration; no live database credentials/service were used.
- Browser camera permission or physical webcam test.
- Native `dlib`/`face-recognition` end-to-end model execution.
- Liveness/anti-spoofing test; no liveness module is implemented.

Only the executed results recorded at package creation time should be treated as passed. A passing mocked unit test does not establish real-world recognition accuracy.
