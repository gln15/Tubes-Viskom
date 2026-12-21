"""Production inference pipeline for ThoraxGround (FastAPI & Docker ready).

Zero training/plotting overhead: uses pure OpenCV, PyTorch, PyDICOM, and Transformers.
Supports both file paths and raw bytes (PNG/JPG/DICOM) directly from HTTP uploads.
"""

from __future__ import annotations

import argparse
import io
import json
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pydicom
import torch
from transformers import AutoTokenizer, MarianMTModel, MarianTokenizer

from thoraxground.model import (
    CLINICAL_SYNONYMS,
    DEFAULT_MODEL_CFG,
    box_zone,
    load_thoraxground_checkpoint,
)

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]

IMG_SIZE = int(DEFAULT_MODEL_CFG["IMG_SIZE"])
MAX_TEXT_LEN = int(DEFAULT_MODEL_CFG["MAX_TEXT_LEN"])


def _first_val(val: Any) -> float:
    """Return the first scalar value from a DICOM MultiValue/sequence."""
    return float(val[0]) if isinstance(val, (pydicom.multival.MultiValue, list, tuple)) else float(val)


def dicom_to_windowed_uint8(dcm: pydicom.dataset.FileDataset) -> np.ndarray:
    """Apply rescale, MONOCHROME1 polarity fix, and adaptive windowing to uint8 [0, 255]."""
    img = dcm.pixel_array.astype(np.float32)

    slope = float(getattr(dcm, "RescaleSlope", 1.0))
    intercept = float(getattr(dcm, "RescaleIntercept", 0.0))
    img = img * slope + intercept

    if getattr(dcm, "PhotometricInterpretation", "") == "MONOCHROME1":
        img = img.max() - img

    wc = getattr(dcm, "WindowCenter", None)
    ww = getattr(dcm, "WindowWidth", None)
    use_meta = wc is not None and ww is not None and _first_val(ww) > 1.0

    if use_meta:
        wl, width = _first_val(wc), _first_val(ww)
        low, high = wl - width / 2.0, wl + width / 2.0
        if np.mean((img >= low) & (img <= high)) < 0.25:
            use_meta = False

    if not use_meta:
        fg = img[img > np.percentile(img, 2)]
        low, high = np.percentile(fg if fg.size > 100 else img, [1.0, 99.0])
        wl = (low + high) / 2.0
        width = max(high - low, 1.0)
        low, high = wl - width / 2.0, wl + width / 2.0

    img = np.clip(img, low, high)
    return ((img - low) / max(high - low, 1e-6) * 255.0).astype(np.uint8)


def _is_dicom_bytes(raw: bytes, filename: str | None = None) -> bool:
    if filename and Path(filename).suffix.lower() in (".dcm", ".dicom"):
        return True
    return len(raw) > 132 and raw[128:132] == b"DICM"


def load_cxr_grayscale(
    image_source: str | Path | bytes | np.ndarray,
    filename: str | None = None,
) -> np.ndarray:
    """Load Chest X-Ray from file path, raw bytes (PNG/JPG/DICOM) or a decoded array as uint8 grayscale."""
    if isinstance(image_source, np.ndarray):
        return image_source
    if isinstance(image_source, (bytes, bytearray)):
        raw = bytes(image_source)
        if _is_dicom_bytes(raw, filename):
            dcm = pydicom.dcmread(io.BytesIO(raw), force=True)
            return dicom_to_windowed_uint8(dcm)
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise ValueError("Gagal mendekode byte gambar. Pastikan format PNG/JPG/DICOM valid.")
        return img

    p = Path(image_source)
    if not p.exists():
        raise FileNotFoundError(f"File gambar tidak ditemukan: {p}")
    if p.suffix.lower() in (".dcm", ".dicom"):
        return dicom_to_windowed_uint8(pydicom.dcmread(p))
    img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"Gagal membaca file gambar: {p}")
    return img


class IndonesianClinicalTranslator:
    """Offline Helsinki-NLP MarianMT (ID -> EN) translator with clinical glossary & LRU cache."""

    GLOSSARY: dict[str, str] = {
        "pembesaran aorta": "aortic enlargement",
        "atelektasis": "atelectasis",
        "kalsifikasi": "calcification",
        "kardiomegali": "cardiomegaly",
        "pembesaran jantung": "cardiomegaly",
        "konsolidasi": "consolidation",
        "penyakit paru interstisial": "interstitial lung disease",
        "infiltrat": "infiltration",
        "infiltrasi": "infiltration",
        "opasitas paru": "lung opacity",
        "bercak paru": "lung opacity",
        "nodul atau massa": "nodule or mass",
        "nodul": "pulmonary nodule",
        "massa paru": "focal lung mass",
        "lesi lainnya": "other thoracic lesion",
        "efusi pleura": "pleural effusion",
        "penebalan pleura": "pleural thickening",
        "pneumotoraks": "pneumothorax",
        "fibrosis paru": "pulmonary fibrosis",
        "paru kanan atas": "right upper lung zone",
        "paru kanan tengah": "right mid lung zone",
        "paru kanan bawah": "right lower lung zone",
        "paru kiri atas": "left upper lung zone",
        "paru kiri tengah": "left mid lung zone",
        "paru kiri bawah": "left lower lung zone",
        "paru kanan": "right lung",
        "paru kiri": "left lung",
    }

    _STRIP_PREFIXES = (
        "show me the ",
        "show me ",
        "show the ",
        "detect the ",
        "find the ",
        "please show ",
    )

    def __init__(
        self,
        model_name: str = "Helsinki-NLP/opus-mt-id-en",
        device: str | torch.device = "cpu",
        cache_size: int = 256,
    ) -> None:
        self.device = torch.device(device)
        self.tok = MarianTokenizer.from_pretrained(model_name)
        self.mt = MarianMTModel.from_pretrained(model_name).to(self.device).eval()
        self.mt.requires_grad_(False)
        self._sorted_glossary = sorted(self.GLOSSARY.items(), key=lambda kv: len(kv[0]), reverse=True)
        self._cache_size = cache_size
        self._cache: OrderedDict[str, str] = OrderedDict()

    @torch.inference_mode()
    def translate(self, prompt_id: str) -> str:
        key = prompt_id.strip()
        if not key:
            raise ValueError("Prompt teks tidak boleh kosong.")

        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached

        text = key.lower().rstrip(".")
        for k_id, v_en in self._sorted_glossary:
            text = text.replace(k_id, v_en)

        inp = self.tok(text, return_tensors="pt", truncation=True, max_length=64).to(self.device)
        out = self.mt.generate(**inp, max_new_tokens=48)
        out_text = self.tok.decode(out[0], skip_special_tokens=True).lower().strip().rstrip(".")

        for prefix in self._STRIP_PREFIXES:
            if out_text.startswith(prefix):
                out_text = out_text[len(prefix) :]
        out_text = " ".join(out_text.replace("cardimegaly", "cardiomegaly").split())

        if self._cache_size > 0:
            self._cache[key] = out_text
            if len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return out_text


def render_grounded_bgr(
    orig_gray: np.ndarray,
    bbox_pixel: list[int] | None,
    label_txt: str | None = None,
) -> np.ndarray:
    """Draw cyan bounding box and label onto grayscale X-Ray (returns OpenCV BGR image)."""
    orig_h, orig_w = orig_gray.shape[:2]
    out_bgr = cv2.cvtColor(orig_gray, cv2.COLOR_GRAY2BGR)
    if bbox_pixel is None:
        return out_bgr

    x1, y1, x2, y2 = bbox_pixel
    color_bgr = (255, 229, 0)  # Cyan #00E5FF in BGR
    thickness = max(2, int(min(orig_h, orig_w) * 0.005))
    cv2.rectangle(out_bgr, (x1, y1), (x2, y2), color_bgr, thickness)

    if label_txt:
        font_scale = max(0.55, min(orig_h, orig_w) / 800.0)
        (tw, th), _ = cv2.getTextSize(label_txt, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 2)
        ty = max(y1 - 6, th + 6)
        cv2.rectangle(out_bgr, (x1, ty - th - 6), (x1 + tw + 8, ty + 2), color_bgr, -1)
        cv2.putText(
            out_bgr,
            label_txt,
            (x1 + 4, ty - 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            (0, 0, 0),
            2,
            cv2.LINE_AA,
        )
    return out_bgr


def render_heatmap_overlay_bgr(
    orig_gray: np.ndarray,
    attn_map_2d: np.ndarray,
    bbox_pixel: list[int] | None = None,
    alpha: float = 0.38,
) -> np.ndarray:
    """Blend 16x16 spatial attention map onto original X-Ray using pure OpenCV JET colormap."""
    orig_h, orig_w = orig_gray.shape[:2]
    cam = attn_map_2d.astype(np.float32)
    cam = (cam - cam.min()) / (cam.max() - cam.min() + 1e-6)
    cam_u8 = (cv2.resize(cam, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR) * 255.0).astype(np.uint8)

    base_bgr = cv2.cvtColor(orig_gray, cv2.COLOR_GRAY2BGR)
    heat_bgr = cv2.applyColorMap(cam_u8, cv2.COLORMAP_JET)
    overlay = cv2.addWeighted(base_bgr, 1.0 - alpha, heat_bgr, alpha, 0.0)

    if bbox_pixel is not None:
        x1, y1, x2, y2 = bbox_pixel
        thickness = max(2, int(min(orig_h, orig_w) * 0.004))
        cv2.rectangle(overlay, (x1, y1), (x2, y2), (255, 229, 0), thickness)
    return overlay


def encode_png_bytes(img_bgr: np.ndarray) -> bytes:
    """Encode an OpenCV BGR image to PNG bytes in memory."""
    ok, buf = cv2.imencode(".png", img_bgr)
    if not ok:
        raise RuntimeError("Gagal mengodekan gambar hasil ke format PNG.")
    return buf.tobytes()


class ThoraxGroundPredictor:
    """Thread-safe, singleton-ready inference service for ThoraxGround."""

    def __init__(
        self,
        ckpt_path: str | Path,
        device: str | torch.device | None = None,
        tokenizer_name: str = DEFAULT_MODEL_CFG["TEXT_MODEL"],
        translator_model: str = "Helsinki-NLP/opus-mt-id-en",
        translation_cache_size: int = 256,
    ) -> None:
        self.device = (
            torch.device(device)
            if device is not None
            else torch.device("cuda" if torch.cuda.is_available() else "cpu")
        )
        self.use_amp = self.device.type == "cuda"

        self.model, self.id2class, self.ckpt_meta = load_thoraxground_checkpoint(
            ckpt_path, device=self.device
        )
        self.tokenizer = AutoTokenizer.from_pretrained(tokenizer_name)
        self.translator = IndonesianClinicalTranslator(
            model_name=translator_model, device=self.device, cache_size=translation_cache_size
        )

    def _preprocess_image(self, orig_gray: np.ndarray) -> torch.Tensor:
        img_512 = cv2.resize(orig_gray, (IMG_SIZE, IMG_SIZE), interpolation=cv2.INTER_AREA)
        img_f = img_512.astype(np.float32) * (1.0 / 255.0)
        img_rgb = np.stack((img_f, img_f, img_f), axis=0)
        img_norm = (img_rgb - IMAGENET_MEAN) / IMAGENET_STD
        return torch.from_numpy(img_norm).unsqueeze(0).to(self.device, non_blocking=True)

    @property
    def calibrated_conf_threshold(self) -> float | None:
        """Threshold calibrated on the validation split at training time, if the checkpoint has one."""
        return self.ckpt_meta.get("calibrated_conf_threshold")

    def _tokenize(self, phrases: list[str]) -> tuple[torch.Tensor, torch.Tensor]:
        tok = self.tokenizer(
            phrases,
            padding="max_length",
            truncation=True,
            max_length=MAX_TEXT_LEN,
            return_tensors="pt",
        )
        return (
            tok["input_ids"].to(self.device, non_blocking=True),
            tok["attention_mask"].to(self.device, non_blocking=True),
        )

    def _decode(
        self,
        out: tuple[torch.Tensor, ...],
        i: int,
        orig_w: int,
        orig_h: int,
        conf_threshold: float,
        prob_nofind_threshold: float,
        with_heatmap: bool,
    ) -> dict[str, Any]:
        """Item i of a batched forward pass -> decision, box and location (one rule for every endpoint)."""
        p_box, p_conf, p_cls = out[:3]
        bbox_norm = p_box[i].float().cpu().numpy()
        conf = float(torch.sigmoid(p_conf[i]).item())
        probs_cls = torch.softmax(p_cls[i].float(), dim=-1)
        cls_id = int(probs_cls.argmax().item())
        prob_no_finding = float(probs_cls[14].item())
        finding_detected = (
            (conf >= conf_threshold) and (cls_id != 14) and (prob_no_finding < prob_nofind_threshold)
        )
        # The box is always returned (PRD FR-AI-04); it is only drawn when a finding is detected.
        bbox_norm_list = [round(float(v), 4) for v in bbox_norm]
        side, zone = box_zone(bbox_norm_list)
        return {
            "detected": finding_detected,
            "status": "ANOMALI TERDETEKSI" if finding_detected else "TIDAK DITEMUKAN",
            "class_id": cls_id,
            "class_name": self.id2class[cls_id],
            "confidence": round(conf, 4),
            "prob_no_finding": round(prob_no_finding, 4),
            "image_size": {"width": orig_w, "height": orig_h},
            "bbox_normalized": bbox_norm_list,
            "bbox_pixel": [
                int(bbox_norm[0] * orig_w),
                int(bbox_norm[1] * orig_h),
                int(bbox_norm[2] * orig_w),
                int(bbox_norm[3] * orig_h),
            ],
            "location": {"side": side, "zone": zone},
            "attention_map": np.round(out[3][i].float().cpu().numpy(), 5).tolist() if with_heatmap else None,
        }

    @torch.inference_mode()
    def predict(
        self,
        image_source: str | Path | bytes | np.ndarray,
        prompt_id: str,
        conf_threshold: float = 0.50,
        prob_nofind_threshold: float = 0.50,
        return_heatmap: bool = True,
        return_overlay_bytes: bool = False,
        filename: str | None = None,
    ) -> dict[str, Any]:
        """Run end-to-end grounding: Load -> MarianMT -> ThoraxGround -> Hard Negative Check."""
        t0 = time.perf_counter()

        orig_gray = load_cxr_grayscale(image_source, filename=filename)
        orig_h, orig_w = orig_gray.shape[:2]
        img_tensor = self._preprocess_image(orig_gray)

        prompt_en = self.translator.translate(prompt_id)
        input_ids, attn_mask = self._tokenize([prompt_en])

        with torch.amp.autocast("cuda", enabled=self.use_amp):
            out = self.model(img_tensor, input_ids, attn_mask, return_attn=return_heatmap)

        result = self._decode(
            out, 0, orig_w, orig_h, conf_threshold, prob_nofind_threshold, with_heatmap=return_heatmap
        )
        result.update(prompt_id=prompt_id, prompt_en=prompt_en)
        result["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

        if return_overlay_bytes:
            drawn_bbox = result["bbox_pixel"] if result["detected"] else None
            label = f"{result['class_name']} ({result['confidence'] * 100:.1f}%)" if drawn_bbox else None
            result["grounded_png_bytes"] = encode_png_bytes(
                render_grounded_bgr(orig_gray, drawn_bbox, label_txt=label)
            )
            if result["attention_map"] is not None:
                attn_np = np.asarray(result["attention_map"], dtype=np.float32)
                result["heatmap_png_bytes"] = encode_png_bytes(
                    render_heatmap_overlay_bgr(orig_gray, attn_np, bbox_pixel=drawn_bbox)
                )

        return result

    @torch.inference_mode()
    def screen(
        self,
        image_source: str | Path | bytes | np.ndarray,
        class_ids: list[int] | None = None,
        conf_threshold: float = 0.50,
        prob_nofind_threshold: float = 0.50,
        filename: str | None = None,
    ) -> list[dict[str, Any]]:
        """Ground every finding class on one image: the image is encoded once, the phrases in one batch.

        The phrase is the class's canonical English term (the deterministic val/test phrase without a
        location), so no translation runs.
        """
        ids = list(range(14)) if class_ids is None else class_ids
        orig_gray = load_cxr_grayscale(image_source, filename=filename)
        orig_h, orig_w = orig_gray.shape[:2]
        phrases = [CLINICAL_SYNONYMS[c][0] for c in ids]
        input_ids, attn_mask = self._tokenize(phrases)
        with torch.amp.autocast("cuda", enabled=self.use_amp):
            v_feat = self.model.encode_image(self._preprocess_image(orig_gray))
            out = self.model.ground_features(v_feat, input_ids, attn_mask, return_attn=True)
        results = []
        for i, (cid, phrase) in enumerate(zip(ids, phrases, strict=True)):
            r = self._decode(out, i, orig_w, orig_h, conf_threshold, prob_nofind_threshold, with_heatmap=True)
            r.update(query_class_id=cid, query_class_name=self.id2class[cid], prompt_en=phrase)
            results.append(r)
        return results


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ThoraxGround CLI Inference Sanity Check")
    parser.add_argument("--ckpt", required=True, help="Path to best_thoraxground.pt")
    parser.add_argument("--image", required=True, help="Path to Chest X-Ray (PNG/JPG/DICOM)")
    parser.add_argument("--prompt", required=True, help="Indonesian clinical prompt")
    parser.add_argument("--threshold", type=float, default=0.50, help="Confidence threshold")
    parser.add_argument("--out-grounded", default=None, help="Optional PNG path for grounded output")
    parser.add_argument("--out-heatmap", default=None, help="Optional PNG path for heatmap overlay")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    predictor = ThoraxGroundPredictor(ckpt_path=args.ckpt)
    need_imgs = bool(args.out_grounded or args.out_heatmap)
    res = predictor.predict(
        image_source=args.image,
        prompt_id=args.prompt,
        conf_threshold=args.threshold,
        return_heatmap=bool(args.out_heatmap),
        return_overlay_bytes=need_imgs,
    )

    if args.out_grounded and "grounded_png_bytes" in res:
        Path(args.out_grounded).write_bytes(res.pop("grounded_png_bytes"))
    else:
        res.pop("grounded_png_bytes", None)

    if args.out_heatmap and "heatmap_png_bytes" in res:
        Path(args.out_heatmap).write_bytes(res.pop("heatmap_png_bytes"))
    else:
        res.pop("heatmap_png_bytes", None)

    print(json.dumps(res, indent=2, ensure_ascii=False))
