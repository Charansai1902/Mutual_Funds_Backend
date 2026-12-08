"""Shared pytest fixtures and synthetic KYC document/image builders."""

import io
import shutil
import tempfile

import cv2
import numpy as np
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFont
from rest_framework.test import APIClient

from apps.accounts.models import ConsentRecord, User
from apps.applicants.models import Applicant


@pytest.fixture(autouse=True)
def temp_media_root(settings):
    """Isolate MEDIA_ROOT in a temporary directory per test."""
    tmpdir = tempfile.mkdtemp(prefix="kyc_test_media_")
    settings.MEDIA_ROOT = tmpdir
    # Disable throttling during automated test runs
    settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
        "anon": "1000/minute",
        "user": "1000/minute",
        "auth": "1000/minute",
        "verification": "1000/minute",
    }
    yield tmpdir
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def applicant_user(db):
    user = User.objects.create_user(
        username="applicant1",
        email="applicant1@example.com",
        password="StrongPassword123!",
        role=User.Role.APPLICANT,
    )
    ConsentRecord.objects.create(
        user=user,
        purpose=ConsentRecord.Purpose.KYC_PROCESSING,
        consent_given=True,
        consent_version="v1.0",
    )
    return user


@pytest.fixture
def second_applicant_user(db):
    user = User.objects.create_user(
        username="applicant2",
        email="applicant2@example.com",
        password="StrongPassword123!",
        role=User.Role.APPLICANT,
    )
    ConsentRecord.objects.create(
        user=user,
        purpose=ConsentRecord.Purpose.KYC_PROCESSING,
        consent_given=True,
        consent_version="v1.0",
    )
    return user


@pytest.fixture
def officer_user(db):
    return User.objects.create_user(
        username="officer1",
        email="officer1@example.com",
        password="OfficerPassword123!",
        role=User.Role.KYC_OFFICER,
    )


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        username="admin1",
        email="admin1@example.com",
        password="AdminPassword123!",
        role=User.Role.ADMIN,
    )


@pytest.fixture
def applicant_profile(applicant_user):
    profile = Applicant(
        user=applicant_user,
        full_name="Aarav Kumar Sharma",
        contact_email="applicant1@example.com",
    )
    profile.phone_number = "9876543210"
    profile.address = "221B MG Road, Bengaluru"
    profile.save()
    return profile


def build_synthetic_portrait(variant: int = 0, size: int = 260, noise_seed: int | None = None) -> np.ndarray:
    """
    Generate a smoothly shaded synthetic frontal face image with strong Haar-cascade facial contrast
    (dark eye regions, bright nose bridge, eyebrows, lips, cheeks, jawline).
    variant=0 and variant=1 produce distinct facial geometries.
    """
    img = np.full((size, size, 3), 230, dtype=np.float32)
    cx, cy = size // 2, size // 2
    y_grid, x_grid = np.ogrid[:size, :size]
    rx, ry = (72.0, 92.0) if variant == 0 else (66.0, 86.0)
    dist = ((x_grid - cx) / rx) ** 2 + ((y_grid - cy) / ry) ** 2
    inside = dist <= 1.0
    skin_base = np.array([185, 200, 222], dtype=np.float32) if variant == 0 else np.array([150, 170, 200], dtype=np.float32)
    shade = np.clip(1.05 - 0.35 * dist, 0.55, 1.05)
    for c in range(3):
        img[:, :, c] = np.where(inside, skin_base[c] * shade, 230.0)

    img = img.astype(np.uint8)
    hair_color = (35, 30, 28) if variant == 0 else (65, 45, 35)
    cv2.ellipse(img, (cx, cy - 58), (int(rx), 40), 0, 180, 360, hair_color, -1)

    eye_y = cy - 14 if variant == 0 else cy - 18
    eye_dx = 28 if variant == 0 else 24
    cv2.ellipse(img, (cx - eye_dx, eye_y), (19, 13), 0, 0, 360, (95, 105, 125), -1)
    cv2.ellipse(img, (cx + eye_dx, eye_y), (19, 13), 0, 0, 360, (95, 105, 125), -1)
    cv2.rectangle(img, (cx - eye_dx - 17, eye_y - 18), (cx - eye_dx + 15, eye_y - 11), (30, 25, 22), -1)
    cv2.rectangle(img, (cx + eye_dx - 15, eye_y - 18), (cx + eye_dx + 17, eye_y - 11), (30, 25, 22), -1)
    cv2.rectangle(img, (cx - 8, eye_y - 8), (cx + 8, cy + 20), (215, 226, 242), -1)
    cv2.ellipse(img, (cx - 30, cy + 16), (20, 14), 0, 0, 360, (210, 222, 240), -1)
    cv2.ellipse(img, (cx + 30, cy + 16), (20, 14), 0, 0, 360, (210, 222, 240), -1)

    for ex in (cx - eye_dx, cx + eye_dx):
        cv2.ellipse(img, (ex, eye_y), (12, 7), 0, 0, 360, (245, 245, 245), -1)
        cv2.circle(img, (ex, eye_y), 6, (18, 18, 18), -1)

    cv2.ellipse(img, (cx, cy + 22), (14, 6), 0, 0, 180, (95, 105, 125), -1)
    mouth_w = 24 if variant == 0 else 32
    cv2.ellipse(img, (cx, cy + 46), (mouth_w, 8), 0, 0, 360, (80, 65, 120), -1)
    cv2.line(img, (cx - mouth_w + 2, cy + 46), (cx + mouth_w - 2, cy + 46), (40, 30, 55), 3)

    if variant == 1:
        cv2.ellipse(img, (cx, cy + 56), (48, 30), 0, 0, 180, (55, 45, 40), 12)
        cv2.rectangle(img, (cx - eye_dx - 18, eye_y - 12), (cx - eye_dx + 18, eye_y + 12), (20, 20, 20), 3)
        cv2.rectangle(img, (cx + eye_dx - 18, eye_y - 12), (cx + eye_dx + 18, eye_y + 12), (20, 20, 20), 3)

    img = cv2.GaussianBlur(img, (5, 5), 1.2)
    if noise_seed is not None:
        rng = np.random.default_rng(noise_seed)
        noise = rng.integers(-6, 7, size=img.shape, dtype=np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    return img


def _load_font(size: int = 24):
    for path in (
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def build_synthetic_pan_bytes(
    *,
    name: str = "AARAV KUMAR SHARMA",
    father_name: str = "RAJESH SHARMA",
    dob: str = "15/08/1994",
    pan_number: str = "ABCDE1234F",
    face_variant: int | None = 0,
) -> bytes:
    """Create a synthetic PAN card PNG image with text and an optional embedded portrait."""
    canvas = Image.new("RGB", (900, 560), color=(232, 243, 252))
    draw = ImageDraw.Draw(canvas)
    title_font = _load_font(28)
    body_font = _load_font(24)

    draw.rectangle([(15, 15), (885, 545)], outline=(40, 80, 140), width=4)
    draw.text((40, 35), "INCOME TAX DEPARTMENT", fill=(20, 40, 90), font=title_font)
    draw.text((40, 75), "GOVT. OF INDIA", fill=(20, 40, 90), font=body_font)
    draw.text((40, 130), "Permanent Account Number", fill=(60, 60, 60), font=body_font)
    draw.text((40, 165), pan_number, fill=(10, 10, 10), font=title_font)
    draw.text((40, 235), f"Name: {name}", fill=(10, 10, 10), font=body_font)
    draw.text((40, 290), f"Father's Name: {father_name}", fill=(10, 10, 10), font=body_font)
    draw.text((40, 345), f"Date of Birth: {dob}", fill=(10, 10, 10), font=body_font)

    if face_variant is not None:
        face_bgr = build_synthetic_portrait(variant=face_variant, size=220)
        face_rgb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
        face_pil = Image.fromarray(face_rgb)
        canvas.paste(face_pil, (645, 290))
        draw.rectangle([(643, 288), (867, 512)], outline=(120, 140, 170), width=2)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def build_synthetic_aadhaar_bytes(
    *,
    name: str = "AARAV KUMAR SHARMA",
    dob: str = "15/08/1994",
    gender: str = "MALE",
    aadhaar_number: str = "9876 5432 1098",
    face_variant: int | None = 0,
) -> bytes:
    """Create a synthetic Aadhaar card PNG image with text and an optional embedded portrait."""
    canvas = Image.new("RGB", (900, 560), color=(252, 248, 244))
    draw = ImageDraw.Draw(canvas)
    title_font = _load_font(28)
    body_font = _load_font(24)

    draw.rectangle([(15, 15), (885, 545)], outline=(180, 70, 50), width=4)
    draw.text((40, 35), "GOVERNMENT OF INDIA", fill=(30, 30, 30), font=title_font)
    draw.text((40, 75), "Unique Identification Authority of India", fill=(140, 50, 40), font=body_font)
    draw.text((310, 160), f"Name: {name}", fill=(10, 10, 10), font=body_font)
    draw.text((310, 215), f"DOB: {dob}", fill=(10, 10, 10), font=body_font)
    draw.text((310, 270), f"Gender: {gender}", fill=(10, 10, 10), font=body_font)
    draw.text((290, 445), aadhaar_number, fill=(10, 10, 10), font=title_font)

    if face_variant is not None:
        face_bgr = build_synthetic_portrait(variant=face_variant, size=220)
        face_rgb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
        face_pil = Image.fromarray(face_rgb)
        canvas.paste(face_pil, (45, 150))

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


def build_synthetic_live_bytes(face_variant: int = 0, noise_seed: int | None = 42) -> bytes:
    """Create a synthetic live applicant selfie PNG image."""
    face_bgr = build_synthetic_portrait(variant=face_variant, size=300, noise_seed=noise_seed)
    ok, encoded = cv2.imencode(".png", face_bgr)
    assert ok
    return encoded.tobytes()


def to_uploaded_file(filename: str, content: bytes, content_type: str = "image/png") -> SimpleUploadedFile:
    return SimpleUploadedFile(filename, content, content_type=content_type)
