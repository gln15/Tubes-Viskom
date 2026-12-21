from __future__ import annotations

import io
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

from app.config import Settings
from app.main import create_app


class FakePredictor:
    """Stands in for ThoraxGroundPredictor: same output keys, no model download."""

    def __init__(self, calibrated_conf_threshold: float | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.calibrated_conf_threshold = calibrated_conf_threshold

    def predict(self, image_source: np.ndarray, prompt_id: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append({"shape": image_source.shape, "prompt": prompt_id, **kwargs})
        h, w = image_source.shape[:2]
        detected = kwargs["conf_threshold"] <= 0.8
        return {
            "detected": detected,
            "class_id": 10,
            "class_name": "Pleural effusion",
            "confidence": 0.8,
            "prob_no_finding": 0.05,
            "prompt_en": "cat photo" if "kucing" in prompt_id else "pleural effusion in right lung",
            "image_size": {"width": w, "height": h},
            "bbox_normalized": [0.1, 0.5, 0.4, 0.9],
            "bbox_pixel": [int(0.1 * w), int(0.5 * h), int(0.4 * w), int(0.9 * h)],
            "location": {"side": "right", "zone": "lower"},
            "attention_map": [[1 / 256] * 16 for _ in range(16)] if kwargs["return_heatmap"] else None,
        }

    def screen(self, image_source: np.ndarray, **kwargs: Any) -> list[dict[str, Any]]:
        """Class k gets confidence k/14, so the threshold splits the 14 rows predictably."""
        self.calls.append({"shape": image_source.shape, "screen": True, **kwargs})
        rows = []
        for k in range(14):
            conf = round(k / 14, 4)
            rows.append(
                {
                    "query_class_id": k,
                    "query_class_name": f"class {k}",
                    "prompt_en": f"phrase {k}",
                    "detected": conf >= kwargs["conf_threshold"],
                    "confidence": conf,
                    "class_id": k,
                    "class_name": f"class {k}",
                    "prob_no_finding": 0.1,
                    "bbox_normalized": [0.1, 0.5, 0.4, 0.9],
                    "location": {"side": "right", "zone": "lower"},
                    "attention_map": [[1 / 256] * 16 for _ in range(16)],
                }
            )
        return rows


def cxr_like(h: int = 600, w: int = 500) -> np.ndarray:
    """Grayscale gradient that passes the CXR sanity guard."""
    return np.tile(np.linspace(0, 255, w, dtype=np.uint8), (h, 1))


def encode(img: np.ndarray, ext: str) -> bytes:
    ok, buf = cv2.imencode(ext, img)
    assert ok
    return buf.tobytes()


def dicom_bytes(h: int = 600, w: int = 500) -> bytes:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Rows, ds.Columns = h, w
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    ds.PixelData = np.tile(np.linspace(0, 4095, w, dtype=np.uint16), (h, 1)).tobytes()
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


@pytest.fixture
def predictor() -> FakePredictor:
    return FakePredictor()


@pytest.fixture
def make_client(predictor: FakePredictor):
    def _make(**overrides: Any) -> TestClient:
        settings = Settings(_env_file=None, **{"auth_disabled": True, **overrides})
        return TestClient(create_app(settings, predictor=predictor))

    return _make


@pytest.fixture
def client(make_client) -> TestClient:
    with make_client() as c:
        yield c
