"""Response schemas (PRD §8.5 / §8.6)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    cuda_available: bool
    model_version: str
    warm: bool


class ErrorResponse(BaseModel):
    status: Literal["error"]
    error_code: str
    message: str
    request_id: str | None


class Location(BaseModel):
    """Zone of the box centre in PATIENT terms (PA/AP: image left = patient right)."""

    side: Literal["right", "left", "central"]
    zone: Literal["upper", "mid", "lower"]


class GroundResponse(BaseModel):
    status: Literal["success"]
    request_id: str
    model_version: str
    prompt_original_id: str
    prompt_translated_en: str
    finding_detected: bool
    confidence_score: float
    threshold_used: float
    prob_nofind_threshold_used: float  # finding_detected also needs prob_no_finding below this
    class_id: int
    class_name: str
    prob_no_finding: float
    bbox_normalized: list[float]  # [x1, y1, x2, y2] in [0, 1], relative to the original image
    bbox_pixels: list[int]  # [x1, y1, x2, y2] in original-image pixels
    image_size: list[int]  # [width, height]
    location: Location
    input_format: Literal["png", "jpeg", "dicom"]
    attention_map: list[list[float]] | None
    grounded_image_base64: str | None
    heatmap_image_base64: str | None = None  # attention overlay PNG, only with return_image=true
    preview_image_base64: str | None = None
    warnings: list[Literal["QUERY_OUT_OF_VOCAB"]]
    inference_time_ms: int
    # "stored": image + result saved to the history (PRD v1.2); record_id lets the doctor attach notes.
    retention_policy: Literal["zero_retention_purged", "stored"]
    record_id: str | None = None


class ScreenFinding(BaseModel):
    query_class_id: int  # the finding class that was asked for
    query_class_name: str
    prompt_en: str
    finding_detected: bool
    confidence_score: float
    class_id: int  # the class the model predicts for this phrase
    class_name: str
    prob_no_finding: float
    bbox_normalized: list[float]
    location: Location
    attention_map: list[list[float]]


class ScreenResponse(BaseModel):
    status: Literal["success"]
    request_id: str
    model_version: str
    threshold_used: float
    prob_nofind_threshold_used: float
    image_size: list[int]  # [width, height]
    input_format: Literal["png", "jpeg", "dicom"]
    findings: list[ScreenFinding]  # one per finding class (14), in class-id order
    inference_time_ms: int
    # "stored": image + result saved to the history (PRD v1.2); record_id lets the doctor attach notes.
    retention_policy: Literal["zero_retention_purged", "stored"]
    record_id: str | None = None
