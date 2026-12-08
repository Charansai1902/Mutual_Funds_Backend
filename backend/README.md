# Mutual Fund KYC Verification Backend

Backend-only REST API built with **Django 6.1.4**, **Django REST Framework 3.18.3**, **Simple JWT 5.5.1**, and **DRF Spectacular 0.30.0** for Mutual Fund investor identity verification.

> **Compliance Notice:** Automated OCR extraction, facial similarity scoring, and fuzzy name matching are assistive pre-screening tools only. They do **not** verify official PAN/Aadhaar document authenticity with NSDL, Protean, UIDAI, or KRA systems, and single uploaded photographs do **not** prove live human presence without an authorized liveness detection provider.

## Architecture

```text
backend/
├── manage.py
├── requirements.txt
├── .env.example
├── pytest.ini
├── core/
│   ├── settings.py          # Environment config, JWT, DRF, Spectacular, thresholds, throttles
│   ├── urls.py              # /admin/, /api/v1/..., /api/schema/, /api/docs/, /api/redoc/
│   ├── security.py          # Fernet encryption/decryption, PAN/Aadhaar/phone masking, log sanitization
│   ├── permissions.py       # Role-based & object-level permissions
│   └── exceptions.py        # Consistent API error formatting
└── apps/
    ├── accounts/            # Custom User (APPLICANT, KYC_OFFICER, ADMIN), JWT auth, ConsentRecord
    ├── applicants/          # Applicant profile with encrypted PII & masked output
    ├── documents/           # Validated, encrypted-at-rest document storage & retention policy
    ├── ocr/                 # OCRProvider interface, Tesseract adapter, PAN/Aadhaar parsers
    ├── face_verification/   # FaceVerificationProvider, LivenessProvider, 3 face comparisons
    ├── name_matching/       # Normalization, initial handling, and PAN name matching
    ├── kyc/                 # KYCApplication workflow, results aggregation, officer review, dashboard
    ├── audit/               # Immutable AuditLog with redacted metadata
    └── notifications/       # NotificationService interface and lifecycle alerts
```

## Setup & Running Locally

```bash
cd backend
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Ensure tesseract is installed on PATH (e.g. `brew install tesseract` on macOS)
python manage.py migrate
python manage.py runserver
```

### API Documentation
- Swagger UI: `http://127.0.0.1:8000/api/docs/`
- ReDoc: `http://127.0.0.1:8000/api/redoc/`
- OpenAPI Schema: `http://127.0.0.1:8000/api/schema/`

### Running Tests
```bash
cd backend
.venv/bin/pytest
```

### Data Retention Purge Command
```bash
cd backend
.venv/bin/python manage.py purge_expired_kyc_documents
```

## Key API Endpoints (`/api/v1/`)

- **Auth**: `POST auth/register/`, `POST auth/login/`, `POST auth/token/refresh/`, `POST auth/logout/`, `GET auth/profile/`, `GET/POST auth/consent/`
- **Applicants**: `POST applicants/`, `GET applicants/me/`, `GET/PATCH applicants/{id}/`
- **Documents**: `POST documents/upload/`, `GET documents/`, `GET/DELETE documents/{id}/`
- **OCR**: `POST verification/ocr/pan/`, `POST verification/ocr/aadhaar/`
- **Face Verification**: `POST verification/face/pan-aadhaar/`, `POST verification/face/pan-live/`, `POST verification/face/aadhaar-live/`
- **Name Matching**: `POST verification/name/pan/`
- **KYC Workflow**: `POST/GET kyc/applications/`, `GET kyc/applications/{id}/`, `POST kyc/applications/{id}/submit/`, `GET kyc/applications/{id}/results/`, `POST kyc/applications/{id}/review/`
- **Dashboard & Audit (Officer/Admin)**: `GET dashboard/summary/`, `GET dashboard/applications/`, `GET audit/logs/`
