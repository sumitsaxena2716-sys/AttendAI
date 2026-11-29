# AttendAI Data Flow, Flowcharts and Algorithms

## Attendance data flow

```mermaid
flowchart TD
    A[Student starts an attendance method] --> B{Method}
    B -->|QR then face| C[Validate QR/session token]
    C --> D[Capture/upload face image]
    D --> E[Match with registered encrypted embedding]
    B -->|OTP| F[Validate session and OTP hash]
    B -->|Manual| G[Teacher-authorized selection]
    E --> H[Central attendance engine]
    F --> H
    G --> H
    H --> I[Validate active session and enrollment]
    I --> J[Check duplicate attendance]
    J --> K[Insert attendance record]
    K --> L[Dashboard/report reads updated record]
```

## QR-to-face algorithm

1. Teacher creates an attendance session and obtains a time-limited QR token.
2. Student scans the QR; server validates token and expiry.
3. Student uploads/captures one face image for the pending session.
4. Server validates image size/type and detects exactly one face.
5. Server compares the probe encoding with the student's registered encrypted embedding.
6. On a match, the attendance engine rechecks session, enrollment and duplicate constraints before insert.

## OTP algorithm

1. Authorized teacher generates a cryptographically random six-digit code for an active session.
2. Server stores a salted PBKDF2 hash and expiry, not the plaintext code.
3. Student submits session identifier and OTP.
4. Server checks active session, expiry, attempt limit, enrollment and single-use status.
5. Successful verification calls the shared attendance engine.

## Central attendance engine

The shared engine validates the session and enrollment, checks whether the student already has a record for that session, and inserts the attendance method/status. A database uniqueness constraint remains the final duplicate guard.

## Analytics algorithm

Attendance rates are descriptive: attended records (Present + Late) divided by eligible recorded sessions. Risk labels are threshold-based and require a minimum number of records. Anomaly flags identify unusual late/rejected patterns for human review only; they do not alter attendance or assert misconduct.

## Explicit session closure

Only the teacher's explicit close-session action should trigger absent backfill for enrolled students with no attendance row. Camera shutdown, QR expiry or an OTP timeout must not close a session or mark students absent.
