"""Face verification helpers. Requires the optional face-recognition package."""
import io
import json
import os
import warnings
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}


class FaceModuleUnavailable(RuntimeError):
    pass


class FaceValidationError(ValueError):
    pass


def _library():
    try:
        import face_recognition
        import numpy as np
        return face_recognition, np
    except ImportError as exc:
        raise FaceModuleUnavailable(
            "Face verification dependencies are not installed. Install dependencies with: pip install -r requirements.txt."
        ) from exc


def encode_uploaded_face(file_storage):
    if not file_storage or not file_storage.filename:
        raise FaceValidationError("Please capture or select a face image.")
    if file_storage.mimetype not in ALLOWED_MIME:
        raise FaceValidationError("Only JPG, PNG or WEBP images are accepted.")
    raw = file_storage.read(MAX_IMAGE_BYTES + 1)
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise FaceValidationError("Image is empty or exceeds the 5 MB limit.")
    # Validate the actual file signature and decoded dimensions before handing
    # untrusted bytes to the native dlib decoder.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as checked:
                if checked.format not in {"JPEG", "PNG", "WEBP"}:
                    raise FaceValidationError("The uploaded file is not a supported image.")
                width, height = checked.size
                if width < 64 or height < 64 or width * height > MAX_IMAGE_PIXELS:
                    raise FaceValidationError("Image dimensions are invalid or too large.")
                checked.verify()
    except FaceValidationError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise FaceValidationError("The uploaded image is invalid or unsafe to process.") from exc

    face_recognition, np = _library()
    try:
        image = face_recognition.load_image_file(io.BytesIO(raw))
        locations = face_recognition.face_locations(image, model="hog")
        if len(locations) != 1:
            raise FaceValidationError("Image must contain exactly one clearly visible face.")
        encodings = face_recognition.face_encodings(image, known_face_locations=locations)
        if len(encodings) != 1 or not np.isfinite(encodings[0]).all():
            raise FaceValidationError("Could not create a valid face encoding. Try another image.")
        return encodings[0].astype(float).tolist(), len(raw)
    except FaceValidationError:
        raise
    except Exception as exc:
        raise FaceValidationError("The image could not be processed. Try a clear JPG or PNG.") from exc


def _fernet():
    key = os.getenv("FACE_ENCRYPTION_KEY")
    if not key:
        raise FaceModuleUnavailable("FACE_ENCRYPTION_KEY is not configured. Generate one and add it to .env.")
    try:
        from cryptography.fernet import Fernet
        return Fernet(key.encode("ascii"))
    except Exception as exc:
        raise FaceModuleUnavailable("Biometric encryption is unavailable. Check FACE_ENCRYPTION_KEY and cryptography.") from exc


def encrypt_embedding(encoding):
    token = _fernet().encrypt(json.dumps(encoding, separators=(",", ":")).encode("utf-8"))
    # MySQL JSON column stores this as a JSON string, not as plaintext numeric values.
    return json.dumps(token.decode("ascii"))


def _decrypt_embedding(stored_value):
    encrypted_token = json.loads(stored_value)
    return json.loads(_fernet().decrypt(encrypted_token.encode("ascii")).decode("utf-8"))


def compare_face(known_json, candidate):
    face_recognition, np = _library()
    try:
        known = np.asarray(_decrypt_embedding(known_json), dtype=float)
        probe = np.asarray(candidate, dtype=float)
        if known.shape != (128,) or probe.shape != (128,):
            return False, None
        distance = float(face_recognition.face_distance([known], probe)[0])
        matched = bool(face_recognition.compare_faces([known], probe, tolerance=0.48)[0])
        confidence = max(0.0, min(100.0, (1.0 - distance) * 100.0))
        return matched, round(confidence, 2)
    except (ValueError, TypeError, json.JSONDecodeError):
        return False, None
