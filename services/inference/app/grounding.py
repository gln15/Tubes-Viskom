"""Grounding orchestration: validate -> decode -> predict -> response, with in-memory purge."""

from __future__ import annotations

import base64
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

import cv2
import numpy as np
import torch
from thoraxground.inference import (
    IndonesianClinicalTranslator,
    encode_png_bytes,
    render_grounded_bgr,
    render_heatmap_overlay_bgr,
)
from thoraxground.model import ID2CLASS

from app.config import Settings
from app.errors import ApiError
from app.schemas import GroundResponse, ScreenFinding, ScreenResponse
from app.upload import decode_upload

PROMPT_MIN_CHARS = 3
PROMPT_MAX_CHARS = 200
DISCLAIMER = "ThoraxGround: alat bantu visualisasi, BUKAN diagnosis klinis. Prototipe akademik."

# English finding terms the model was trained on; a translation with none of them is out of vocabulary.
KNOWN_TERMS = tuple(
    {v for v in IndonesianClinicalTranslator.GLOSSARY.values()}
    | {name.lower() for name in ID2CLASS.values()}
    | {
        "aort",
        "atelecta",
        "calcif",
        "cardi",
        "heart",
        "consolidat",
        "interstitial",
        "infiltra",
        "opacit",
        "nodul",
        "mass",
        "lesion",
        "effusion",
        "pleura",
        "pneumothorax",
        "fibros",
        "normal",
        "no finding",
        "pneumonia",
    }
)


class Predictor(Protocol):
    calibrated_conf_threshold: float | None

    def predict(self, image_source: Any, prompt_id: str, **kwargs: Any) -> dict[str, Any]: ...

    def screen(self, image_source: Any, **kwargs: Any) -> list[dict[str, Any]]: ...


# Saves (image, history row) and returns the record id, or None when history is off.
Store = Callable[[np.ndarray, dict[str, Any]], str | None]


def _finding_row(f: dict[str, Any]) -> dict[str, Any]:
    keys = ("class_id", "class_name", "confidence_score", "prob_no_finding", "bbox_normalized", "location")
    return {"query_class_id": f.get("query_class_id"), "finding_detected": f["finding_detected"]} | {
        k: f[k] for k in keys
    }


def _history_row(resp: GroundResponse | ScreenResponse, findings: list[dict[str, Any]]) -> dict[str, Any]:
    ground_resp = isinstance(resp, GroundResponse)
    return {
        "kind": "ground" if ground_resp else "screen",
        "prompt": resp.prompt_original_id if ground_resp else None,
        "prompt_en": resp.prompt_translated_en if ground_resp else None,
        "image_width": resp.image_size[0],
        "image_height": resp.image_size[1],
        "input_format": resp.input_format,
        "model_version": resp.model_version,
        "threshold_used": resp.threshold_used,
        "prob_nofind_threshold_used": resp.prob_nofind_threshold_used,
        "finding_detected": any(f["finding_detected"] for f in findings),
        "findings": [_finding_row(f) for f in findings],
    }


def _stored(resp: GroundResponse | ScreenResponse, gray: np.ndarray, store: Store | None) -> None:
    findings = (
        [resp.model_dump()] if isinstance(resp, GroundResponse) else [f.model_dump() for f in resp.findings]
    )
    record_id = store(gray, _history_row(resp, findings)) if store else None
    if record_id:
        resp.record_id = record_id
        resp.retention_policy = "stored"


# shortcut: one inference at a time per process (translator cache and GPU memory are not shared-safe);
# raise Cloud Run instances, not threads, when load grows.
_predict_lock = threading.Lock()


def validate_prompt(prompt: str) -> str:
    text = prompt.strip()
    if not PROMPT_MIN_CHARS <= len(text) <= PROMPT_MAX_CHARS:
        raise ApiError(400, "INVALID_PROMPT", f"Kueri harus {PROMPT_MIN_CHARS}–{PROMPT_MAX_CHARS} karakter.")
    return text


def _with_disclaimer(bgr: np.ndarray) -> np.ndarray:
    """Append a black strip with the clinical disclaimer under the image (AGENTS.md rule 17)."""
    h, w = bgr.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, _), _ = cv2.getTextSize(DISCLAIMER, font, 1.0, 1)
    scale = 0.96 * w / tw
    thickness = max(1, int(scale * 1.5))
    # Thicker strokes widen the text; re-fit so it is not clipped on the right.
    (tw, _), _ = cv2.getTextSize(DISCLAIMER, font, scale, thickness)
    scale *= 0.94 * w / tw
    (_, th), base = cv2.getTextSize(DISCLAIMER, font, scale, thickness)
    strip = np.zeros((th + base + 16, w, 3), dtype=np.uint8)
    cv2.putText(
        strip, DISCLAIMER, (int(0.02 * w), th + 8), font, scale, (255, 255, 255), thickness, cv2.LINE_AA
    )
    return np.vstack([bgr, strip])


def ground(
    predictor: Predictor,
    settings: Settings,
    data: bytes,
    prompt: str,
    threshold: float,
    return_image: bool,
    return_attention: bool,
    request_id: str,
    store: Store | None = None,
) -> GroundResponse:
    t0 = time.perf_counter()
    gray: np.ndarray | None = None
    result: dict[str, Any] | None = None
    try:
        prompt_id = validate_prompt(prompt)
        gray, fmt = decode_upload(data, settings.max_image_bytes, settings.max_dicom_bytes)
        with _predict_lock:
            result = predictor.predict(
                gray,
                prompt_id,
                conf_threshold=threshold,
                prob_nofind_threshold=settings.prob_nofind_threshold,
                return_heatmap=return_attention or return_image,  # the heatmap PNG needs attention too
                return_overlay_bytes=False,
            )

        image_b64 = heatmap_b64 = None
        if return_image:
            label = f"{result['class_name']} ({result['confidence'] * 100:.1f}%)"
            drawn = result["bbox_pixel"] if result["detected"] else None
            png = encode_png_bytes(_with_disclaimer(render_grounded_bgr(gray, drawn, label_txt=label)))
            image_b64 = base64.b64encode(png).decode("ascii")
            if result["attention_map"] is not None:
                attn = np.asarray(result["attention_map"], dtype=np.float32)
                heat = encode_png_bytes(
                    _with_disclaimer(render_heatmap_overlay_bgr(gray, attn, bbox_pixel=drawn))
                )
                heatmap_b64 = base64.b64encode(heat).decode("ascii")

        preview_b64 = None
        if fmt == "dicom":
            ok, buf = cv2.imencode(".jpg", gray, [cv2.IMWRITE_JPEG_QUALITY, 90])
            if ok:
                preview_b64 = base64.b64encode(buf.tobytes()).decode("ascii")
            del buf

        prompt_en = result["prompt_en"]
        resp = GroundResponse(
            status="success",
            request_id=request_id,
            model_version=settings.model_version,
            prompt_original_id=prompt_id,
            prompt_translated_en=prompt_en,
            finding_detected=result["detected"],
            confidence_score=result["confidence"],
            threshold_used=threshold,
            prob_nofind_threshold_used=settings.prob_nofind_threshold,
            class_id=result["class_id"],
            class_name=result["class_name"],
            prob_no_finding=result["prob_no_finding"],
            bbox_normalized=result["bbox_normalized"],
            bbox_pixels=result["bbox_pixel"],
            image_size=[result["image_size"]["width"], result["image_size"]["height"]],
            location=result["location"],
            input_format=fmt,
            attention_map=result.get("attention_map") if return_attention else None,
            grounded_image_base64=image_b64,
            heatmap_image_base64=heatmap_b64,
            preview_image_base64=preview_b64,
            warnings=[] if any(t in prompt_en.lower() for t in KNOWN_TERMS) else ["QUERY_OUT_OF_VOCAB"],
            inference_time_ms=round((time.perf_counter() - t0) * 1000),
            retention_policy="zero_retention_purged",
        )
        _stored(resp, gray, store)
        return resp
    finally:
        # Drop the request's references to the image; only the history store keeps its own copy.
        del data, gray, result
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def screen(
    predictor: Predictor,
    settings: Settings,
    data: bytes,
    threshold: float,
    request_id: str,
    store: Store | None = None,
) -> ScreenResponse:
    """Ground all 14 finding classes on one image (one image encoding, one batched fusion pass)."""
    t0 = time.perf_counter()
    gray: np.ndarray | None = None
    results: list[dict[str, Any]] | None = None
    try:
        gray, fmt = decode_upload(data, settings.max_image_bytes, settings.max_dicom_bytes)
        with _predict_lock:
            results = predictor.screen(
                gray, conf_threshold=threshold, prob_nofind_threshold=settings.prob_nofind_threshold
            )
        resp = ScreenResponse(
            status="success",
            request_id=request_id,
            model_version=settings.model_version,
            threshold_used=threshold,
            prob_nofind_threshold_used=settings.prob_nofind_threshold,
            image_size=[gray.shape[1], gray.shape[0]],
            input_format=fmt,
            findings=[
                ScreenFinding(
                    query_class_id=r["query_class_id"],
                    query_class_name=r["query_class_name"],
                    prompt_en=r["prompt_en"],
                    finding_detected=r["detected"],
                    confidence_score=r["confidence"],
                    class_id=r["class_id"],
                    class_name=r["class_name"],
                    prob_no_finding=r["prob_no_finding"],
                    bbox_normalized=r["bbox_normalized"],
                    location=r["location"],
                    attention_map=r["attention_map"],
                )
                for r in results
            ],
            inference_time_ms=round((time.perf_counter() - t0) * 1000),
            retention_policy="zero_retention_purged",
        )
        _stored(resp, gray, store)
        return resp
    finally:
        del data, gray, results
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def to_png(settings: Settings, data: bytes) -> bytes:
    """Validate and decode an upload (DICOM windowing included) into a lossless 8-bit grayscale PNG.

    Analysing that PNG gives the same pixels as the DICOM, but later requests upload a few MB instead
    of the raw DICOM and skip DICOM parsing.
    """
    gray: np.ndarray | None = None
    try:
        gray, _ = decode_upload(data, settings.max_image_bytes, settings.max_dicom_bytes)
        return encode_png_bytes(gray)
    finally:
        del data, gray
