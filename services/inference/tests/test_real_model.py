"""End-to-end check with the real checkpoint and the sample DICOMs. Run with THORAXGROUND_SLOW=1."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import cxr_like, encode

SAMPLES = Path(os.environ.get("THORAXGROUND_SAMPLES", Path(__file__).parent / "samples"))

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(os.environ.get("THORAXGROUND_SLOW") != "1", reason="set THORAXGROUND_SLOW=1"),
]


@pytest.fixture(scope="module")
def real_client():
    settings = Settings(auth_disabled=True)
    if not settings.ckpt_path.exists():
        pytest.skip(f"checkpoint not found: {settings.ckpt_path}")
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.mark.parametrize("name", ["foto_uji1.dicom", "foto_uji2.dicom"])
def test_real_dicom(real_client, name):
    path = SAMPLES / name
    if not path.exists():
        pytest.skip(f"sample not found: {path}")
    resp = real_client.post(
        "/api/v1/ground",
        files={"image": (name, path.read_bytes())},
        data={"prompt": "Deteksi area efusi pleura", "return_image": "true"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    x1, y1, x2, y2 = body["bbox_normalized"]
    assert 0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0
    assert 0.0 <= body["confidence_score"] <= 1.0
    assert len(body["attention_map"]) == 16
    grounded, heatmap = (
        cv2.imdecode(np.frombuffer(base64.b64decode(body[k]), np.uint8), cv2.IMREAD_COLOR)
        for k in ("grounded_image_base64", "heatmap_image_base64")
    )
    assert heatmap.shape == grounded.shape
    assert not np.array_equal(heatmap, grounded)  # the colour overlay is really there
    print(
        name,
        {
            k: body[k]
            for k in (
                "prompt_translated_en",
                "finding_detected",
                "class_name",
                "confidence_score",
                "bbox_pixels",
                "image_size",
                "inference_time_ms",
            )
        },
    )


@pytest.mark.parametrize("ext", [".png", ".jpg"])
def test_real_png_jpeg(real_client, ext):
    resp = real_client.post(
        "/api/v1/ground",
        files={"image": ("x" + ext, encode(cxr_like(1024, 1024), ext))},
        data={"prompt": "kardiomegali"},
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.parametrize("name", ["foto_uji1.dicom", "foto_uji2.dicom"])
def test_real_preprocess_then_screen(real_client, name):
    path = SAMPLES / name
    if not path.exists():
        pytest.skip(f"sample not found: {path}")
    png = real_client.post("/api/v1/preprocess", files={"image": (name, path.read_bytes())})
    assert png.status_code == 200, png.text
    body = real_client.post("/api/v1/screen", files={"image": ("x.png", png.content)}).json()
    assert len(body["findings"]) == 14
    # The batched screening row equals a single query with the same English phrase.
    single = real_client.post(
        "/api/v1/ground", files={"image": ("x.png", png.content)}, data={"prompt": "efusi pleura"}
    ).json()
    if single["prompt_translated_en"] == "pleural effusion":
        assert abs(body["findings"][10]["confidence_score"] - single["confidence_score"]) < 1e-3
    print(
        name,
        f"dicom {path.stat().st_size // 1024} KB -> png {len(png.content) // 1024} KB,",
        f"screen {body['inference_time_ms']} ms, ground {single['inference_time_ms']} ms,",
        f"thr {body['threshold_used']}",
        [(f["query_class_name"], f["confidence_score"], f["finding_detected"]) for f in body["findings"]],
    )
