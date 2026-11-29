import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from modules import face


class Upload:
    filename = "capture.jpg"
    mimetype = "image/jpeg"

    def __init__(self, raw):
        self._stream = io.BytesIO(raw)

    def read(self, size=-1):
        return self._stream.read(size)


def jpeg_bytes():
    image = Image.new("RGB", (160, 160), "white")
    output = io.BytesIO()
    image.save(output, format="JPEG")
    return output.getvalue()


def test_rejects_missing_image():
    with pytest.raises(face.FaceValidationError, match="capture or select"):
        face.encode_uploaded_face(None)


def test_rejects_non_image_mime():
    upload = Upload(jpeg_bytes())
    upload.mimetype = "text/plain"
    with pytest.raises(face.FaceValidationError, match="Only JPG"):
        face.encode_uploaded_face(upload)


def test_rejects_image_with_no_face(monkeypatch):
    fake = SimpleNamespace(
        load_image_file=lambda stream: np.zeros((160, 160, 3), dtype=np.uint8),
        face_locations=lambda image, model="hog": [],
        face_encodings=lambda image, known_face_locations=None: [],
    )
    monkeypatch.setattr(face, "_library", lambda: (fake, np))
    with pytest.raises(face.FaceValidationError, match="exactly one"):
        face.encode_uploaded_face(Upload(jpeg_bytes()))


def test_rejects_multiple_faces(monkeypatch):
    fake = SimpleNamespace(
        load_image_file=lambda stream: np.zeros((160, 160, 3), dtype=np.uint8),
        face_locations=lambda image, model="hog": [(1, 30, 30, 1), (40, 80, 80, 40)],
        face_encodings=lambda image, known_face_locations=None: [np.zeros(128), np.ones(128)],
    )
    monkeypatch.setattr(face, "_library", lambda: (fake, np))
    with pytest.raises(face.FaceValidationError, match="exactly one"):
        face.encode_uploaded_face(Upload(jpeg_bytes()))


def test_rejects_non_finite_encoding(monkeypatch):
    fake = SimpleNamespace(
        load_image_file=lambda stream: np.zeros((160, 160, 3), dtype=np.uint8),
        face_locations=lambda image, model="hog": [(1, 30, 30, 1)],
        face_encodings=lambda image, known_face_locations=None: [np.full(128, np.nan)],
    )
    monkeypatch.setattr(face, "_library", lambda: (fake, np))
    with pytest.raises(face.FaceValidationError, match="valid face encoding"):
        face.encode_uploaded_face(Upload(jpeg_bytes()))


def test_compare_face_rejects_wrong_embedding_shape(monkeypatch):
    monkeypatch.setattr(face, "_decrypt_embedding", lambda value: [0.0] * 127)
    fake = SimpleNamespace()
    monkeypatch.setattr(face, "_library", lambda: (fake, np))
    matched, confidence = face.compare_face("encrypted", [0.0] * 128)
    assert matched is False
    assert confidence is None
