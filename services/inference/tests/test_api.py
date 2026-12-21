from __future__ import annotations

import base64
import json
import logging
import tempfile

import cv2
import numpy as np
import pytest

from tests.conftest import cxr_like, dicom_bytes, encode

PROMPT = "efusi pleura di paru kanan"


def post(client, data: bytes, filename: str = "x.png", **form):
    return client.post(
        "/api/v1/ground",
        files={"image": (filename, data, "application/octet-stream")},
        data={"prompt": PROMPT, **form},
    )


def assert_error(resp, status: int, code: str) -> None:
    assert resp.status_code == status, resp.text
    body = resp.json()
    assert body["status"] == "error"
    assert body["error_code"] == code
    assert body["message"]
    assert body["request_id"] == resp.headers["X-Request-ID"]


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["warm"] is True
    assert set(body) == {"status", "cuda_available", "model_version", "warm"}


@pytest.mark.parametrize(
    ("data", "fmt"),
    [
        (encode(cxr_like(), ".png"), "png"),
        (encode(cxr_like(), ".jpg"), "jpeg"),
        (dicom_bytes(), "dicom"),
    ],
)
def test_ground_accepts_png_jpeg_dicom(client, predictor, data, fmt):
    resp = post(client, data)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["input_format"] == fmt
    assert body["image_size"] == [500, 600]
    assert predictor.calls[-1]["shape"] == (600, 500)  # decoded to 2-D grayscale
    assert body["prompt_original_id"] == PROMPT
    assert body["finding_detected"] is True
    assert body["bbox_pixels"] == [50, 300, 200, 540]
    assert len(body["attention_map"]) == 16
    assert body["grounded_image_base64"] is None
    assert (body["preview_image_base64"] is not None) == (fmt == "dicom")
    assert body["warnings"] == []
    assert body["location"] == {"side": "right", "zone": "lower"}
    assert body["prob_nofind_threshold_used"] == 0.5
    assert body["retention_policy"] == "zero_retention_purged"


def test_format_comes_from_magic_bytes_not_filename(client):
    resp = post(client, encode(cxr_like(), ".png"), filename="scan.dcm")
    assert resp.json()["input_format"] == "png"


def test_text_file_named_png_is_415(client):
    assert_error(post(client, b"hello, not an image" * 20, filename="x.png"), 415, "UNSUPPORTED_MEDIA")


def test_truncated_png_is_415(client):
    assert_error(post(client, encode(cxr_like(), ".png")[:200]), 415, "UNSUPPORTED_MEDIA")


def test_corrupt_dicom_is_415(client):
    assert_error(post(client, dicom_bytes()[:400]), 415, "UNSUPPORTED_MEDIA")


def test_oversize_png_is_413_dicom_limit_separate(make_client):
    png = encode(cxr_like(), ".png")
    with make_client(max_image_bytes=len(png) - 1, max_dicom_bytes=10_000_000) as c:
        assert_error(post(c, png), 413, "PAYLOAD_TOO_LARGE")
        assert post(c, dicom_bytes()).status_code == 200


def test_oversize_body_rejected_before_parsing(make_client):
    with make_client(max_image_bytes=1000, max_dicom_bytes=1000) as c:
        assert_error(post(c, b"\x89PNG\r\n\x1a\n" + b"0" * 200_000), 413, "PAYLOAD_TOO_LARGE")


def test_colour_photo_is_not_chest_xray(client):
    photo = np.zeros((600, 500, 3), dtype=np.uint8)
    photo[..., 2] = 255  # pure red
    assert_error(post(client, encode(photo, ".jpg")), 422, "NOT_CHEST_XRAY")


@pytest.mark.parametrize(("h", "w"), [(200, 200), (300, 700)])
def test_too_small_or_wrong_aspect_is_not_chest_xray(client, h, w):
    assert_error(post(client, encode(cxr_like(h, w), ".png")), 422, "NOT_CHEST_XRAY")


@pytest.mark.parametrize("prompt", ["   ", "ab", "x" * 201])
def test_invalid_prompt_400(client, prompt):
    resp = client.post(
        "/api/v1/ground",
        files={"image": ("x.png", encode(cxr_like(), ".png"))},
        data={"prompt": prompt},
    )
    assert_error(resp, 400, "INVALID_PROMPT")


def test_prompt_is_stripped_and_200_multibyte_chars_ok(client, predictor):
    resp = client.post(
        "/api/v1/ground",
        files={"image": ("x.png", encode(cxr_like(), ".png"))},
        data={"prompt": "  " + "é" * 200 + "  "},
    )
    assert resp.status_code == 200
    assert predictor.calls[-1]["prompt"] == "é" * 200


def test_missing_image_is_uniform_422(client):
    assert_error(client.post("/api/v1/ground", data={"prompt": PROMPT}), 422, "UNPROCESSABLE_ENTITY")


def test_custom_threshold_controls_finding(client, predictor):
    body = post(client, encode(cxr_like(), ".png"), confidence_threshold="0.9").json()
    assert body["threshold_used"] == 0.9
    assert body["finding_detected"] is False
    assert body["bbox_normalized"] == [0.1, 0.5, 0.4, 0.9]  # still sent (FR-AI-04)


def test_threshold_out_of_range_422(client):
    assert_error(
        post(client, encode(cxr_like(), ".png"), confidence_threshold="1.5"), 422, "UNPROCESSABLE_ENTITY"
    )


def test_return_image_gives_png_with_disclaimer_strip(client):
    body = post(client, encode(cxr_like(), ".png"), return_image="true").json()
    png = base64.b64decode(body["grounded_image_base64"])
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[1] == 500 and img.shape[0] > 600  # disclaimer strip appended below
    heat = cv2.imdecode(
        np.frombuffer(base64.b64decode(body["heatmap_image_base64"]), np.uint8), cv2.IMREAD_COLOR
    )
    assert heat.shape == img.shape  # same size, same disclaimer strip


def test_heatmap_image_only_with_return_image(client):
    assert post(client, encode(cxr_like(), ".png")).json()["heatmap_image_base64"] is None
    body = post(client, encode(cxr_like(), ".png"), return_image="true", return_attention="false").json()
    assert body["heatmap_image_base64"] is not None and body["attention_map"] is None


@pytest.mark.parametrize("width", [500, 2517])
def test_disclaimer_text_not_clipped(width):
    from app.grounding import _with_disclaimer

    out = _with_disclaimer(np.zeros((3000, width, 3), np.uint8))
    strip = out[3000:]
    assert strip.max() > 0 and strip[:, -int(0.01 * width) :].max() == 0  # right margin stays empty


def test_return_attention_false(client):
    assert post(client, encode(cxr_like(), ".png"), return_attention="false").json()["attention_map"] is None


def test_out_of_vocab_warning(client):
    resp = client.post(
        "/api/v1/ground",
        files={"image": ("x.png", encode(cxr_like(), ".png"))},
        data={"prompt": "foto kucing"},
    )
    assert resp.json()["warnings"] == ["QUERY_OUT_OF_VOCAB"]


def test_log_has_only_allowed_keys_and_no_prompt(client, caplog):
    with caplog.at_level(logging.INFO, logger="thoraxground"):
        post(client, encode(cxr_like(), ".png"))
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "thoraxground"]
    assert len(lines) == 1
    assert set(lines[0]) == {"request_id", "path", "status", "latency_ms"}
    assert "efusi" not in caplog.text


def test_large_upload_never_spooled_to_disk(client, monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("upload was written to a temp file on disk")

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail)
    rng = np.random.default_rng(0)
    noisy = np.clip(cxr_like(1400, 1400).astype(np.int16) + rng.integers(-20, 20, (1400, 1400)), 0, 255)
    data = encode(noisy.astype(np.uint8), ".png")
    assert len(data) > 1024 * 1024  # above Starlette's default 1 MB spool limit
    assert post(client, data).status_code == 200


def test_unexpected_error_is_uniform_500_without_details(client, predictor, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("secret patient detail")

    monkeypatch.setattr(predictor, "predict", boom)
    resp = post(client, encode(cxr_like(), ".png"))
    assert_error(resp, 500, "INFERENCE_ERROR")
    assert "secret" not in resp.text


def test_cors_allows_web_origin_only(client):
    def preflight(origin: str):
        return client.options(
            "/api/v1/ground",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )

    assert (
        preflight("http://localhost:3000").headers.get("access-control-allow-origin")
        == "http://localhost:3000"
    )
    assert "access-control-allow-origin" not in preflight("https://evil.example").headers


def test_screen_returns_all_classes_with_one_threshold(client, predictor):
    resp = client.post("/api/v1/screen", files={"image": ("x.png", encode(cxr_like(), ".png"))})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [f["query_class_id"] for f in body["findings"]] == list(range(14))
    assert body["threshold_used"] == 0.5 and body["prob_nofind_threshold_used"] == 0.5
    assert predictor.calls[-1]["conf_threshold"] == 0.5
    assert [f["finding_detected"] for f in body["findings"]] == [k / 14 >= 0.5 for k in range(14)]
    assert body["findings"][0]["location"] == {"side": "right", "zone": "lower"}
    assert body["image_size"] == [500, 600] and body["retention_policy"] == "zero_retention_purged"


def test_screen_custom_threshold_and_errors(client, predictor):
    png = encode(cxr_like(), ".png")
    body = client.post(
        "/api/v1/screen", files={"image": ("x.png", png)}, data={"confidence_threshold": "0.9"}
    ).json()
    assert body["threshold_used"] == 0.9
    assert sum(f["finding_detected"] for f in body["findings"]) == 1  # only 13/14
    assert_error(
        client.post("/api/v1/screen", files={"image": ("x.png", b"not an image" * 30)}),
        415,
        "UNSUPPORTED_MEDIA",
    )


def test_default_threshold_comes_from_calibrated_checkpoint(make_client, predictor):
    predictor.calibrated_conf_threshold = 0.7
    png = encode(cxr_like(), ".png")
    with make_client() as c:
        assert post(c, png).json()["threshold_used"] == 0.7
        assert c.post("/api/v1/screen", files={"image": ("x.png", png)}).json()["threshold_used"] == 0.7
    with make_client(default_threshold=0.4) as c:  # an explicit env value wins
        assert post(c, png).json()["threshold_used"] == 0.4


def test_preprocess_dicom_to_lossless_png(client, predictor):
    dcm = dicom_bytes()
    resp = client.post("/api/v1/preprocess", files={"image": ("x.dcm", dcm)})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "image/png"
    png = cv2.imdecode(np.frombuffer(resp.content, np.uint8), cv2.IMREAD_UNCHANGED)
    assert png.shape == (600, 500) and png.dtype == np.uint8
    # Analysing the PNG gives the model exactly the pixels it got from the DICOM.
    from app.upload import decode_upload

    gray_dcm, _ = decode_upload(dcm, 10**7, 10**8)
    gray_png, fmt = decode_upload(resp.content, 10**7, 10**8)
    assert fmt == "png" and np.array_equal(gray_dcm, gray_png)
    assert_error(
        client.post("/api/v1/preprocess", files={"image": ("x.dcm", dcm[:400])}), 415, "UNSUPPORTED_MEDIA"
    )
