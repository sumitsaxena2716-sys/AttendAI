# AttendAI ZIP 3 – AI Face Recognition

This is a coordinated overlay package based on ZIP 2. It is intended to be applied to the same `Working_Project`, not run as a separate application. It retains ZIP 1 and ZIP 2 files and adds the browser webcam capture workflow and face-recognition QA tests.

## What is included

- Student face registration page with browser webcam capture and image-upload fallback.
- QR-verified attendance page with the same webcam capture and upload fallback.
- `static/js/face_camera.js`: requests browser camera permission, captures one JPEG frame, attaches it to the existing protected form, and stops all camera tracks after capture, submit, page exit, or explicit stop.
- Existing `modules/face` implementation retained: image signature/format and size checks, exactly-one-face detection, 128-dimensional encoding validation, encrypted embedding storage, and face-distance matching.
- Existing face routes retained: registration is tied to the logged-in student; verification requires a pending QR session, active session, enrollment, valid server-side expiry and a successful match; successful attendance uses the shared `mark_attendance()` service.
- Unit tests for missing/invalid image, zero/multiple faces, non-finite encoding and invalid embedding shape.

## Webcam workflow

1. Student opens face registration or scans a valid QR and reaches the face verification page.
2. Student grants camera permission and captures one frame, or selects an image using the upload fallback.
3. Browser sends the JPEG/image through the existing CSRF-protected form.
4. Server validates the image and detects exactly one face.
5. Registration stores only the encrypted face encoding; the uploaded image is not written to disk.
6. Attendance verification compares the submitted encoding with the student's encrypted registered encoding.
7. The existing route validates the session's 120-second server-side expiry, enrollment and duplicate status before calling the centralized attendance engine.

## Dependencies and setup

The existing `requirements.txt` already lists `face-recognition`, `dlib`, `numpy`, `Pillow`, and `cryptography`; this package does not add another runtime dependency. `face-recognition`/`dlib` are native dependencies and may require C++ build tools or a compatible prebuilt wheel on Windows. If installation fails, do not remove the optional dependency: install a compatible Python/dlib build or use the image-upload fallback only after the server-side face library is installed.

Set `FACE_ENCRYPTION_KEY` in `.env` using:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep this key private and back it up securely. If the key is lost, stored face embeddings cannot be decrypted. Never commit `.env` or the key to Git.

## Browser requirements

Camera access requires HTTPS in deployment; `http://localhost` is allowed for local development. The browser must support `getUserMedia`, `canvas.toBlob`, and `DataTransfer`. If webcam access is blocked or unsupported, use the file upload input. Camera tracks are explicitly stopped by the page script.

## Important scope and limitations

- This is **single-frame webcam capture**, not continuous real-time multi-person video recognition. Face detection and matching happen server-side on the submitted frame.
- Exactly one face is accepted. No face or multiple faces are rejected; unknown faces fail matching and do not receive attendance.
- No liveness detection or anti-spoofing is implemented. A photo/video presentation attack is therefore not reliably prevented; do not describe this as spoof-proof.
- The old reference project is a Tkinter/OpenCV + Excel desktop application. Its hard-coded teacher password (`admin123`) and its local Excel attendance writer were not copied. They are incompatible with AttendAI's authenticated Flask roles, centralized MySQL attendance engine and security requirements.
- The legacy reference's timing rule (before 09:00 Present, 09:00–09:15 Late, after 09:15 teacher password approval) is documented in the source but is not copied as a web authorization flow because its password is hard-coded. Current AttendAI face attendance preserves the existing web app's `present` status behavior. A secure teacher approval policy can be added in the dedicated security/manual-attendance phase.
- Face similarity threshold remains the existing `0.48`; the displayed confidence is a distance-derived indicator, not a calibrated probability or biometric accuracy score.
- The server-side face dependency and a working browser camera were not available for a full hardware/browser integration test in this packaging environment.

## Apply ZIP 3

1. Keep the original project untouched.
2. Extract this package into the same `Working_Project` directory used for ZIP 1 and ZIP 2, allowing the listed files to merge/replace.
3. Do not create a second database or a separate Flask app.
4. Ensure `.env` has a valid `FACE_ENCRYPTION_KEY` and your existing `SECRET_KEY`/MySQL settings.
5. Install dependencies from the combined project's `requirements.txt`.
6. Run the combined test suite. Apply database migrations only after backing up your database; ZIP 3 itself adds no database migration.
7. Start the Flask application and test camera permissions on `localhost` or HTTPS.

## Verification performed

See `ZIP3_TEST_REPORT.md` for actual automated test results. Live MySQL, browser permission and physical webcam tests are explicitly not claimed by this package.
