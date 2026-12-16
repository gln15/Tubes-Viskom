"""In-memory upload validation and decoding: magic bytes, size limits, CXR sanity guard."""

from __future__ import annotations

import io
from typing import Literal

import cv2
import numpy as np
import pydicom
from thoraxground.inference import dicom_to_windowed_uint8

from app import MAX_IMAGE_PIXELS
from app.errors import ApiError

ImageFormat = Literal["png", "jpeg", "dicom"]

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
DICOM_MAGIC_OFFSET = 128

UNSUPPORTED = ApiError(
    415, "UNSUPPORTED_MEDIA", "Format file tidak didukung atau file rusak. Gunakan JPG, PNG, atau DICOM."
)


def sniff_format(data: bytes) -> ImageFormat | None:
    """Detect the format from magic bytes only; the client's file name and MIME type are not trusted."""
    if data.startswith(PNG_MAGIC):
        return "png"
    if data.startswith(JPEG_MAGIC):
        return "jpeg"
    if data[DICOM_MAGIC_OFFSET : DICOM_MAGIC_OFFSET + 4] == b"DICM":
        return "dicom"
    return None


def _too_large(limit_bytes: int) -> ApiError:
    return ApiError(
        413, "PAYLOAD_TOO_LARGE", f"Ukuran file melebihi batas {limit_bytes // (1024 * 1024)} MB."
    )


def check_chest_xray(img: np.ndarray) -> None:
    """Reject images that are clearly not a CXR (PRD FR-AI-06). `img` is grayscale or BGR."""
    h, w = img.shape[:2]
    aspect = w / h
    mostly_gray = True
    if img.ndim == 3:
        spread = img.max(axis=2).astype(np.int16) - img.min(axis=2).astype(np.int16)
        mostly_gray = float(np.mean(spread <= 12)) >= 0.90
    if min(h, w) < 256 or not 0.6 <= aspect <= 1.6 or not mostly_gray:
        raise ApiError(422, "NOT_CHEST_XRAY", "Gambar tampaknya bukan rontgen dada PA/AP.")


def decode_upload(data: bytes, max_image_bytes: int, max_dicom_bytes: int) -> tuple[np.ndarray, ImageFormat]:
    """Validate and decode upload bytes into a uint8 grayscale array, entirely in memory."""
    if len(data) > max(max_image_bytes, max_dicom_bytes):
        raise _too_large(max(max_image_bytes, max_dicom_bytes))
    fmt = sniff_format(data)
    if fmt is None:
        raise UNSUPPORTED

    if fmt == "dicom":
        if len(data) > max_dicom_bytes:
            raise _too_large(max_dicom_bytes)
        try:
            dcm = pydicom.dcmread(io.BytesIO(data))
            if int(dcm.Rows) * int(dcm.Columns) > MAX_IMAGE_PIXELS:
                raise _too_large(max_dicom_bytes)
            gray = dicom_to_windowed_uint8(dcm)
        except ApiError:
            raise
        except Exception as exc:  # corrupt file, missing pixel data, unsupported transfer syntax
            raise UNSUPPORTED from exc
        if gray.ndim != 2:  # multi-frame or colour DICOM
            raise UNSUPPORTED
        check_chest_xray(gray)
        return gray, fmt

    if len(data) > max_image_bytes:
        raise _too_large(max_image_bytes)
    # IMREAD_COLOR applies EXIF orientation and converts 16-bit / palette / RGBA to 8-bit BGR.
    bgr = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if bgr is None:  # corrupt, truncated, or above OPENCV_IO_MAX_IMAGE_PIXELS
        raise UNSUPPORTED
    check_chest_xray(bgr)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), fmt
