"""Face extraction, quality validation, similarity comparison, and liveness provider interfaces."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
from django.conf import settings
from rest_framework.exceptions import ValidationError

from apps.documents.document_service import (
    compute_image_quality,
    decode_uploaded_cv2_image,
    load_document_cv2_image,
)
from apps.documents.models import KYCDocument
from apps.kyc.models import KYCApplication

from .models import FaceComparison


FACE_DISCLAIMER = (
    "Facial similarity scores reflect prototype visual feature comparison only and do not "
    "establish liveness, official identity verification, or PAN/Aadhaar document authenticity."
)


@dataclass
class FaceExtractionResult:
    face_detected: bool
    face_count: int
    face_crop: np.ndarray | None
    bbox: tuple[int, int, int, int] | None
    quality: dict[str, Any]
    error: str | None = None


@dataclass
class FaceComparisonOutcome:
    similarity_score: float | None
    comparison_status: str
    liveness_status: str
    provider_name: str
    quality_report: dict[str, Any]
    error_details: str = ""


class LivenessProvider(ABC):
    """Interface for future authorized passive/active liveness detection integrations."""

    name: str = "none"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when an authorized liveness provider is configured."""

    @abstractmethod
    def check_liveness(self, image_bgr: np.ndarray) -> tuple[str, dict[str, Any]]:
        """Evaluate liveness and return (liveness_status, metadata)."""


class UnconfiguredLivenessProvider(LivenessProvider):
    """Explicit placeholder returning NOT_CONFIGURED rather than claiming liveness from a selfie."""

    name = "none"

    def is_configured(self) -> bool:
        return False

    def check_liveness(self, image_bgr: np.ndarray) -> tuple[str, dict[str, Any]]:
        return (
            FaceComparison.LivenessStatus.NOT_CONFIGURED,
            {
                "liveness_provider": self.name,
                "reason": "No authorized liveness provider is configured. Single uploaded images do not prove liveness.",
            },
        )


def get_liveness_provider() -> LivenessProvider:
    configured = (getattr(settings, "KYC_LIVENESS_PROVIDER", "none") or "none").lower()
    if configured == "none":
        return UnconfiguredLivenessProvider()
    return UnconfiguredLivenessProvider()


class FaceVerificationProvider(ABC):
    """Provider interface for facial detection, feature extraction, and comparison."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the face comparison engine is operational."""

    @abstractmethod
    def extract_face(self, image_bgr: np.ndarray) -> FaceExtractionResult:
        """Detect and extract the primary usable face crop from an image."""

    @abstractmethod
    def compare_faces(self, face_a: np.ndarray, face_b: np.ndarray) -> float:
        """Return a normalized similarity score in [0.0, 100.0]."""


class OpenCVFaceVerificationProvider(FaceVerificationProvider):
    """Local OpenCV Haar-cascade detector + HOG/correlation/histogram similarity comparator."""

    name = "opencv_haar_hog"

    def __init__(self):
        cascade_dir = cv2.data.haarcascades
        self.primary_cascade = cv2.CascadeClassifier(f"{cascade_dir}haarcascade_frontalface_default.xml")
        self.alt_cascade = cv2.CascadeClassifier(f"{cascade_dir}haarcascade_frontalface_alt2.xml")
        self.hog = cv2.HOGDescriptor((64, 64), (16, 16), (8, 8), (8, 8), 9)

    def is_available(self) -> bool:
        return not self.primary_cascade.empty()

    def extract_face(self, image_bgr: np.ndarray) -> FaceExtractionResult:
        quality = compute_image_quality(image_bgr)
        if quality.get("is_too_dark"):
            return FaceExtractionResult(
                face_detected=False,
                face_count=0,
                face_crop=None,
                bbox=None,
                quality=quality,
                error="Image is too dark for reliable facial analysis.",
            )

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        gray_eq = cv2.equalizeHist(gray)

        faces = self.primary_cascade.detectMultiScale(
            gray_eq, scaleFactor=1.06, minNeighbors=3, minSize=(36, 36)
        )
        if len(faces) == 0 and not self.alt_cascade.empty():
            faces = self.alt_cascade.detectMultiScale(
                gray_eq, scaleFactor=1.05, minNeighbors=3, minSize=(32, 32)
            )

        if len(faces) == 0:
            return FaceExtractionResult(
                face_detected=False,
                face_count=0,
                face_crop=None,
                bbox=None,
                quality=quality,
                error="No usable face could be detected in the photograph.",
            )

        # Select the largest detected face region
        areas = [w * h for (_, _, w, h) in faces]
        best_idx = int(np.argmax(areas))
        x, y, w, h = [int(v) for v in faces[best_idx]]

        if w < 32 or h < 32:
            return FaceExtractionResult(
                face_detected=False,
                face_count=len(faces),
                face_crop=None,
                bbox=(x, y, w, h),
                quality=quality,
                error="Detected face region is too small for comparison.",
            )

        face_crop = image_bgr[y : y + h, x : x + w]
        face_blur = float(cv2.Laplacian(cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        quality["face_bbox"] = [x, y, w, h]
        quality["face_count"] = len(faces)
        quality["face_blur_variance"] = round(face_blur, 2)

        if quality.get("is_blurry") and face_blur < getattr(settings, "KYC_MIN_BLUR_VARIANCE", 30.0):
            return FaceExtractionResult(
                face_detected=True,
                face_count=len(faces),
                face_crop=None,
                bbox=(x, y, w, h),
                quality=quality,
                error="Detected face region is too blurry for reliable comparison.",
            )

        return FaceExtractionResult(
            face_detected=True,
            face_count=len(faces),
            face_crop=face_crop,
            bbox=(x, y, w, h),
            quality=quality,
        )

    def _compute_hog_embedding(self, face_bgr: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(cv2.resize(face_bgr, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(gray)
        vec = self.hog.compute(gray).flatten().astype(np.float32)
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 1e-8 else vec

    @staticmethod
    def _compute_structural_ncc(face_a: np.ndarray, face_b: np.ndarray) -> float:
        ga = cv2.cvtColor(cv2.resize(face_a, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        gb = cv2.cvtColor(cv2.resize(face_b, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        ga = cv2.equalizeHist(ga).astype(np.float32)
        gb = cv2.equalizeHist(gb).astype(np.float32)
        ga = (ga - np.mean(ga)) / (np.std(ga) + 1e-6)
        gb = (gb - np.mean(gb)) / (np.std(gb) + 1e-6)
        ncc = float(np.mean(ga * gb))
        # Clamp positive Pearson correlation onto [0, 1]
        return max(0.0, min(1.0, ncc))

    @staticmethod
    def _compute_spatial_gradient_similarity(face_a: np.ndarray, face_b: np.ndarray) -> float:
        def grad_hist(img):
            g = cv2.cvtColor(cv2.resize(img, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
            mag = np.sqrt(gx * gx + gy * gy)
            # 4x4 spatial cell mean + std magnitudes -> 32-dim descriptor
            feats = []
            for r in range(0, 64, 16):
                for c in range(0, 64, 16):
                    patch = mag[r : r + 16, c : c + 16]
                    feats.append(float(np.mean(patch)))
                    feats.append(float(np.std(patch)))
            arr = np.array(feats, dtype=np.float32)
            norm = np.linalg.norm(arr)
            return arr / norm if norm > 1e-8 else arr

        va = grad_hist(face_a)
        vb = grad_hist(face_b)
        raw_cos = float(np.dot(va, vb))
        return max(0.0, min(1.0, (raw_cos - 0.60) / 0.40))

    def compare_faces(self, face_a: np.ndarray, face_b: np.ndarray) -> float:
        hog_a = self._compute_hog_embedding(face_a)
        hog_b = self._compute_hog_embedding(face_b)
        raw_hog_cos = float(np.dot(hog_a, hog_b))
        # Calibrate non-negative HOG cosine similarity [0.65, 0.98] -> [0.0, 1.0]
        hog_cal = max(0.0, min(1.0, (raw_hog_cos - 0.65) / 0.33))

        ncc_sim = self._compute_structural_ncc(face_a, face_b)
        grad_sim = self._compute_spatial_gradient_similarity(face_a, face_b)

        combined = 0.50 * hog_cal + 0.35 * ncc_sim + 0.15 * grad_sim
        return round(max(0.0, min(100.0, combined * 100.0)), 2)


class UnavailableFaceProvider(FaceVerificationProvider):
    def __init__(self, name: str):
        self.name = name

    def is_available(self) -> bool:
        return False

    def extract_face(self, image_bgr: np.ndarray) -> FaceExtractionResult:
        raise RuntimeError(f"Face verification provider '{self.name}' is unavailable.")

    def compare_faces(self, face_a: np.ndarray, face_b: np.ndarray) -> float:
        raise RuntimeError(f"Face verification provider '{self.name}' is unavailable.")


def get_face_provider() -> FaceVerificationProvider:
    configured = (getattr(settings, "KYC_FACE_PROVIDER", "opencv") or "opencv").lower()
    if configured == "opencv":
        return OpenCVFaceVerificationProvider()
    return UnavailableFaceProvider(configured)


def _classify_face_score(score: float) -> str:
    match_threshold = getattr(settings, "KYC_FACE_MATCH_THRESHOLD", 70.0)
    review_threshold = getattr(settings, "KYC_FACE_MANUAL_REVIEW_THRESHOLD", 50.0)
    if score >= match_threshold:
        return FaceComparison.ComparisonStatus.MATCH
    if score >= review_threshold:
        return FaceComparison.ComparisonStatus.MANUAL_REVIEW
    return FaceComparison.ComparisonStatus.MISMATCH


def compare_face_images(
    *,
    source_image: np.ndarray,
    target_image: np.ndarray,
    comparison_type: str,
    face_provider: FaceVerificationProvider | None = None,
    liveness_provider: LivenessProvider | None = None,
) -> FaceComparisonOutcome:
    """Compare two images (document-vs-document or document-vs-live) and return real similarity outcome."""
    provider = face_provider or get_face_provider()
    if not provider.is_available():
        return FaceComparisonOutcome(
            similarity_score=None,
            comparison_status=FaceComparison.ComparisonStatus.UNAVAILABLE,
            liveness_status=FaceComparison.LivenessStatus.NOT_APPLICABLE,
            provider_name=provider.name,
            quality_report={},
            error_details=f"Face verification provider '{provider.name}' is unavailable.",
        )

    src_face = provider.extract_face(source_image)
    tgt_face = provider.extract_face(target_image)

    liveness_status = FaceComparison.LivenessStatus.NOT_APPLICABLE
    liveness_meta: dict[str, Any] = {}
    if comparison_type in {
        FaceComparison.ComparisonType.PAN_VS_LIVE,
        FaceComparison.ComparisonType.AADHAAR_VS_LIVE,
    }:
        lp = liveness_provider or get_liveness_provider()
        liveness_status, liveness_meta = lp.check_liveness(target_image)

    quality_report = {
        "source": src_face.quality,
        "target": tgt_face.quality,
        **({"liveness": liveness_meta} if liveness_meta else {}),
    }

    if not src_face.face_detected or src_face.face_crop is None:
        return FaceComparisonOutcome(
            similarity_score=None,
            comparison_status=FaceComparison.ComparisonStatus.FAILED,
            liveness_status=liveness_status,
            provider_name=provider.name,
            quality_report=quality_report,
            error_details=f"Source image error: {src_face.error or 'Face extraction failed.'}",
        )

    if not tgt_face.face_detected or tgt_face.face_crop is None:
        return FaceComparisonOutcome(
            similarity_score=None,
            comparison_status=FaceComparison.ComparisonStatus.FAILED,
            liveness_status=liveness_status,
            provider_name=provider.name,
            quality_report=quality_report,
            error_details=f"Target image error: {tgt_face.error or 'Face extraction failed.'}",
        )

    score = provider.compare_faces(src_face.face_crop, tgt_face.face_crop)
    comp_status = _classify_face_score(score)

    return FaceComparisonOutcome(
        similarity_score=score,
        comparison_status=comp_status,
        liveness_status=liveness_status,
        provider_name=provider.name,
        quality_report=quality_report,
    )


def execute_face_comparison(
    *,
    comparison_type: str,
    source_document: KYCDocument,
    target_document: KYCDocument | None = None,
    live_photo_file=None,
    kyc_application: KYCApplication | None = None,
    face_provider: FaceVerificationProvider | None = None,
    liveness_provider: LivenessProvider | None = None,
) -> FaceComparison:
    """Load encrypted documents/live photo, execute comparison, and persist FaceComparison record."""
    source_img = load_document_cv2_image(source_document)

    if target_document is not None:
        target_img = load_document_cv2_image(target_document)
    elif live_photo_file is not None:
        target_img, _ = decode_uploaded_cv2_image(live_photo_file)
    else:
        raise ValidationError("Either a target_document or live_photo upload is required.")

    outcome = compare_face_images(
        source_image=source_img,
        target_image=target_img,
        comparison_type=comparison_type,
        face_provider=face_provider,
        liveness_provider=liveness_provider,
    )

    return FaceComparison.objects.create(
        kyc_application=kyc_application,
        comparison_type=comparison_type,
        source_document=source_document,
        target_document=target_document,
        similarity_score=outcome.similarity_score,
        comparison_status=outcome.comparison_status,
        liveness_status=outcome.liveness_status,
        provider_name=outcome.provider_name,
        quality_report=outcome.quality_report,
        error_details=outcome.error_details,
    )
