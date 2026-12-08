"""Name normalization and comparison service for entered applicant name vs PAN display name."""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from django.conf import settings

from apps.documents.models import KYCDocument
from apps.kyc.models import KYCApplication
from apps.ocr.ocr_service import run_document_ocr

from .models import NameComparison


HONORIFICS = {"MR", "MRS", "MS", "MISS", "DR", "PROF", "SHRI", "SMT", "KUMARI"}


@dataclass
class NameMatchOutcome:
    entered_name: str
    extracted_pan_name: str
    normalized_entered_name: str
    normalized_pan_name: str
    similarity_score: float | None
    match_status: str
    match_details: dict[str, Any]
    error_details: str = ""


def normalize_name(raw_name: str) -> str:
    """Normalize unicode, casing, punctuation, honorifics, and whitespace."""
    if not raw_name:
        return ""
    ascii_text = (
        unicodedata.normalize("NFKD", raw_name)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    cleaned = re.sub(r"[^A-Za-z\s]", " ", ascii_text).upper()
    tokens = [tok for tok in cleaned.split() if tok]
    while tokens and tokens[0] in HONORIFICS and len(tokens) > 1:
        tokens.pop(0)
    return " ".join(tokens)


def _token_similarity(tok_a: str, tok_b: str) -> tuple[float, bool]:
    """Return (similarity in [0, 1], used_initial_rule)."""
    if tok_a == tok_b:
        return 1.0, False
    # Handle initials (e.g. 'R' vs 'RAJESH')
    if len(tok_a) == 1 and tok_b.startswith(tok_a):
        return 0.85, True
    if len(tok_b) == 1 and tok_a.startswith(tok_b):
        return 0.85, True
    return SequenceMatcher(None, tok_a, tok_b).ratio(), False


def compute_name_similarity(entered_name: str, pan_display_name: str) -> NameMatchOutcome:
    """Compare applicant-entered name with PAN display name and return 0-100 score + status."""
    norm_entered = normalize_name(entered_name)
    norm_pan = normalize_name(pan_display_name)

    if not norm_entered or not norm_pan:
        return NameMatchOutcome(
            entered_name=entered_name,
            extracted_pan_name=pan_display_name,
            normalized_entered_name=norm_entered,
            normalized_pan_name=norm_pan,
            similarity_score=None,
            match_status=NameComparison.MatchStatus.FAILED,
            match_details={"auto_kyc_approved": False},
            error_details="Both entered name and extracted PAN display name are required for comparison.",
        )

    if norm_entered == norm_pan:
        return NameMatchOutcome(
            entered_name=entered_name,
            extracted_pan_name=pan_display_name,
            normalized_entered_name=norm_entered,
            normalized_pan_name=norm_pan,
            similarity_score=100.0,
            match_status=NameComparison.MatchStatus.MATCH,
            match_details={
                "exact_normalized_match": True,
                "initial_expansion_used": False,
                "auto_kyc_approved": False,
                "note": "Exact normalized match. Officer review/official verification still required for KYC approval.",
            },
        )

    tokens_a = norm_entered.split()
    tokens_b = norm_pan.split()

    # Greedy best-match bipartite alignment across tokens
    used_b: set[int] = set()
    pair_scores: list[float] = []
    initial_matches = 0
    for tok_a in tokens_a:
        best_score = 0.0
        best_idx = -1
        best_initial = False
        for idx_b, tok_b in enumerate(tokens_b):
            if idx_b in used_b:
                continue
            sc, is_init = _token_similarity(tok_a, tok_b)
            if sc > best_score:
                best_score = sc
                best_idx = idx_b
                best_initial = is_init
        if best_idx != -1 and best_score >= 0.45:
            used_b.add(best_idx)
            pair_scores.append(best_score)
            if best_initial:
                initial_matches += 1
        else:
            pair_scores.append(0.0)

    max_tokens = max(len(tokens_a), len(tokens_b))
    token_alignment_score = sum(pair_scores) / max_tokens

    sorted_a = " ".join(sorted(tokens_a))
    sorted_b = " ".join(sorted(tokens_b))
    sorted_seq_score = SequenceMatcher(None, sorted_a, sorted_b).ratio()
    raw_seq_score = SequenceMatcher(None, norm_entered, norm_pan).ratio()

    combined = (0.55 * token_alignment_score + 0.25 * sorted_seq_score + 0.20 * raw_seq_score) * 100.0
    score = round(max(0.0, min(100.0, combined)), 2)

    match_threshold = getattr(settings, "KYC_NAME_MATCH_THRESHOLD", 85.0)
    review_threshold = getattr(settings, "KYC_NAME_MANUAL_REVIEW_THRESHOLD", 65.0)

    # Require manual review if initials were used on multiple tokens or score falls in review band
    if initial_matches > 0 and score >= review_threshold and score < 92.0:
        status_val = NameComparison.MatchStatus.MANUAL_REVIEW
    elif score >= match_threshold:
        status_val = NameComparison.MatchStatus.MATCH
    elif score >= review_threshold:
        status_val = NameComparison.MatchStatus.MANUAL_REVIEW
    else:
        status_val = NameComparison.MatchStatus.MISMATCH

    return NameMatchOutcome(
        entered_name=entered_name,
        extracted_pan_name=pan_display_name,
        normalized_entered_name=norm_entered,
        normalized_pan_name=norm_pan,
        similarity_score=score,
        match_status=status_val,
        match_details={
            "exact_normalized_match": False,
            "token_alignment_score": round(token_alignment_score * 100.0, 2),
            "token_sorted_sequence_score": round(sorted_seq_score * 100.0, 2),
            "initial_matches_count": initial_matches,
            "auto_kyc_approved": False,
            "note": "Approximate name similarity never auto-approves KYC.",
        },
    )


def execute_pan_name_comparison(
    *,
    entered_name: str,
    pan_document: KYCDocument | None = None,
    pan_display_name: str = "",
    kyc_application: KYCApplication | None = None,
) -> NameComparison:
    """Resolve PAN display name (running OCR if needed) and persist NameComparison."""
    resolved_pan_name = (pan_display_name or "").strip()
    error_details = ""

    if not resolved_pan_name and pan_document is not None:
        fields = pan_document.extracted_fields if pan_document.extracted_fields_encrypted else {}
        resolved_pan_name = (fields.get("display_name") or "").strip()
        if not resolved_pan_name and pan_document.ocr_status != KYCDocument.OCRStatus.COMPLETED:
            ocr_result = run_document_ocr(pan_document, expected_type=KYCDocument.DocumentType.PAN)
            if ocr_result["ocr_status"] == KYCDocument.OCRStatus.UNAVAILABLE:
                return NameComparison.objects.create(
                    kyc_application=kyc_application,
                    entered_name=entered_name,
                    extracted_pan_name="",
                    normalized_entered_name=normalize_name(entered_name),
                    normalized_pan_name="",
                    similarity_score=None,
                    match_status=NameComparison.MatchStatus.UNAVAILABLE,
                    match_details={"auto_kyc_approved": False},
                    error_details=ocr_result.get("error") or "OCR service unavailable.",
                )
            resolved_pan_name = (ocr_result.get("extracted_fields", {}).get("display_name") or "").strip()
            if not resolved_pan_name:
                error_details = ocr_result.get("error") or "PAN display name could not be extracted via OCR."

    if not resolved_pan_name:
        return NameComparison.objects.create(
            kyc_application=kyc_application,
            entered_name=entered_name,
            extracted_pan_name="",
            normalized_entered_name=normalize_name(entered_name),
            normalized_pan_name="",
            similarity_score=None,
            match_status=NameComparison.MatchStatus.FAILED,
            match_details={"auto_kyc_approved": False},
            error_details=error_details or "Extracted PAN display name is missing.",
        )

    outcome = compute_name_similarity(entered_name, resolved_pan_name)
    return NameComparison.objects.create(
        kyc_application=kyc_application,
        entered_name=outcome.entered_name,
        extracted_pan_name=outcome.extracted_pan_name,
        normalized_entered_name=outcome.normalized_entered_name,
        normalized_pan_name=outcome.normalized_pan_name,
        similarity_score=outcome.similarity_score,
        match_status=outcome.match_status,
        match_details=outcome.match_details,
        error_details=outcome.error_details,
    )
