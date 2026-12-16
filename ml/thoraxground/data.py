"""VinBigData preparation and the grounding dataset (ported from the team's Training2 notebook).

Pipeline: select images -> DICOM to 512 px PNG -> fuse radiologist boxes -> clinical phrases ->
image-level stratified split -> dataset with hard negatives and photometric/affine augmentation.
"""

from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pandas as pd
import pydicom
import torch
from sklearn.model_selection import train_test_split
from torch.utils.data import Dataset, WeightedRandomSampler

from thoraxground.inference import dicom_to_windowed_uint8
from thoraxground.model import ID2CLASS

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]
NO_FINDING = 14
ABNORMAL_IDS = set(range(14))

CLINICAL_SYNONYMS: dict[int, list[str]] = {
    0: ["aortic enlargement", "enlarged aortic knob", "prominent aortic arch", "dilated thoracic aorta"],
    1: ["atelectasis", "pulmonary atelectasis", "lung volume loss", "subsegmental lung collapse"],
    2: ["calcification", "calcified lesion", "pulmonary calcification", "dense calcific opacity"],
    3: ["cardiomegaly", "enlarged cardiac silhouette", "heart enlargement", "increased cardiothoracic ratio"],
    4: ["consolidation", "pulmonary consolidation", "airspace consolidation", "dense parenchymal opacity"],
    5: [
        "interstitial lung disease",
        "ILD",
        "reticular interstitial markings",
        "diffuse interstitial abnormality",
    ],
    6: ["infiltration", "pulmonary infiltrate", "patchy lung infiltration", "airspace infiltrate"],
    7: ["lung opacity", "pulmonary opacity", "hazy parenchymal opacity", "focal lung haziness"],
    8: ["nodule or mass", "pulmonary nodule", "focal lung mass", "circumscribed pulmonary lesion"],
    9: [
        "other thoracic lesion",
        "focal chest abnormality",
        "suspicious pulmonary lesion",
        "abnormal thoracic shadow",
    ],
    10: [
        "pleural effusion",
        "fluid in pleural space",
        "blunting of costophrenic angle",
        "pleural fluid collection",
    ],
    11: ["pleural thickening", "thickened pleura", "apical pleural thickening", "pleural plaque"],
    12: ["pneumothorax", "collapsed lung", "air in pleural space", "visible visceral pleural line"],
    13: ["pulmonary fibrosis", "lung fibrosis", "fibrotic scarring in lung", "linear fibrotic bands"],
    14: [
        "no finding",
        "normal chest radiograph",
        "no acute cardiopulmonary abnormality",
        "clear lung fields",
    ],
}
# Mediastinal/central classes get no left/right lung modifier.
CENTRAL_CLASSES = {0, 3, 14}


# ----------------------------------------------------------------------------- selection & PNGs
def select_images(
    raw_train: pd.DataFrame, no_finding_keep: int, seed: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (abnormal rows, one row per sampled pure 'No finding' image)."""
    abnormal_df = raw_train[raw_train["class_id"] != NO_FINDING].copy()
    abnormal_ids = set(abnormal_df["image_id"].unique())
    pure_nofind = raw_train[
        (raw_train["class_id"] == NO_FINDING) & (~raw_train["image_id"].isin(abnormal_ids))
    ]
    pure_nofind = pure_nofind.drop_duplicates(subset=["image_id"])
    nofind_df = pure_nofind.sample(n=min(no_finding_keep, len(pure_nofind)), random_state=seed).copy()
    return abnormal_df, nofind_df


def convert_dicoms(
    image_ids: list[str], dicom_dir: Path, png_dir: Path, img_size: int, workers: int
) -> pd.DataFrame:
    """Convert DICOMs to img_size x img_size PNGs; return original sizes (image_id, orig_w, orig_h)."""
    png_dir.mkdir(parents=True, exist_ok=True)

    def one(img_id: str) -> tuple[str, int, int]:
        dcm = pydicom.dcmread(dicom_dir / f"{img_id}.dicom")
        orig_h, orig_w = int(dcm.Rows), int(dcm.Columns)
        out_path = png_dir / f"{img_id}.png"
        if not out_path.exists():
            img8 = dicom_to_windowed_uint8(dcm)
            cv2.imwrite(str(out_path), cv2.resize(img8, (img_size, img_size), interpolation=cv2.INTER_AREA))
        return img_id, orig_w, orig_h

    with ThreadPoolExecutor(max_workers=workers) as ex:
        records = list(ex.map(one, image_ids))
    return pd.DataFrame(records, columns=["image_id", "orig_w", "orig_h"])


# ----------------------------------------------------------------------------- box fusion
def _iou(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    x1 = np.maximum(box[0], boxes[:, 0])
    y1 = np.maximum(box[1], boxes[:, 1])
    x2 = np.minimum(box[2], boxes[:, 2])
    y2 = np.minimum(box[3], boxes[:, 3])
    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    area1 = (box[2] - box[0]) * (box[3] - box[1])
    area2 = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    return inter / np.maximum(area1 + area2 - inter, 1e-6)


def fuse_boxes(df_img: pd.DataFrame, iou_thr: float) -> list[dict[str, Any]]:
    """Greedy per-class clustering of radiologist boxes (IoU to cluster mean >= iou_thr), then mean."""
    rows = []
    n_rads = max(df_img["rad_id"].nunique(), 1)
    for cls_id, grp in df_img.groupby("class_id"):
        clusters: list[list[np.ndarray]] = []
        for b in grp[["x_min", "y_min", "x_max", "y_max"]].to_numpy(np.float32):
            if clusters:
                ious = _iou(b, np.array([np.mean(c, axis=0) for c in clusters]))
                best = int(np.argmax(ious))
                if ious[best] >= iou_thr:
                    clusters[best].append(b)
                    continue
            clusters.append([b])
        for c in clusters:
            f = np.clip(np.mean(c, axis=0), 0.0, 1.0)
            if f[2] > f[0] + 1e-4 and f[3] > f[1] + 1e-4:
                rows.append(
                    {
                        "image_id": df_img["image_id"].iloc[0],
                        "class_id": int(cls_id),
                        "class_name": ID2CLASS[int(cls_id)],
                        "x_min": float(f[0]),
                        "y_min": float(f[1]),
                        "x_max": float(f[2]),
                        "y_max": float(f[3]),
                        "has_box": 1.0,
                        "rad_consensus": min(1.0, len(c) / n_rads),
                    }
                )
    return rows


def build_clean_df(
    abnormal_df: pd.DataFrame, nofind_df: pd.DataFrame, dim_df: pd.DataFrame, iou_thr: float
) -> pd.DataFrame:
    """Normalise boxes to [0, 1] of the original image, fuse them, and append 'No finding' rows."""
    abn = abnormal_df.merge(dim_df, on="image_id", how="inner")
    for a, size in (("x_min", "orig_w"), ("x_max", "orig_w"), ("y_min", "orig_h"), ("y_max", "orig_h")):
        abn[a] = np.clip(abn[a] / abn[size], 0.0, 1.0)
    records = []
    for _, grp in abn.groupby("image_id"):
        records.extend(fuse_boxes(grp, iou_thr))
    records += [
        {
            "image_id": i,
            "class_id": NO_FINDING,
            "class_name": "No finding",
            "x_min": 0.0,
            "y_min": 0.0,
            "x_max": 0.0,
            "y_max": 0.0,
            "has_box": 0.0,
            "rad_consensus": 1.0,
        }
        for i in nofind_df["image_id"]
    ]
    clean = pd.DataFrame(records)
    clean["n_same_cls"] = clean.groupby(["image_id", "class_id"])["class_id"].transform("count")
    return clean


# ----------------------------------------------------------------------------- phrases
def spatial_phrase(row: dict[str, Any] | pd.Series) -> str:
    """Box centre -> radiological zone. Image left = patient RIGHT lung (PA/AP convention)."""
    if row["class_id"] in CENTRAL_CLASSES or row["has_box"] == 0:
        return ""
    cx = (row["x_min"] + row["x_max"]) / 2.0
    cy = (row["y_min"] + row["y_max"]) / 2.0
    side = "right" if cx < 0.45 else ("left" if cx > 0.55 else "central")
    zone = "upper" if cy < 0.38 else ("lower" if cy > 0.65 else "mid")
    return (
        f"in the {side} {zone} lung zone" if side != "central" else f"in the central {zone} thoracic region"
    )


def build_prompt(row: dict[str, Any] | pd.Series, augment: bool = False, with_loc: bool = True) -> str:
    """Deterministic phrase for val/test; random synonym + template for training.

    with_loc=False drops the location (which is derived from the ground-truth box) so evaluation
    does not hand the answer's position to the model.
    """
    synonyms = CLINICAL_SYNONYMS[int(row["class_id"])]
    term = random.choice(synonyms) if augment else synonyms[0]
    loc = spatial_phrase(row) if with_loc else ""
    if row["class_id"] == NO_FINDING:
        return term
    if not augment:
        return f"{term} {loc}".strip()
    # Several boxes of the same class on one image: the location is needed to disambiguate.
    if row.get("n_same_cls", 1) > 1 and loc:
        templates = [
            f"{term} {loc}",
            f"localize {term} {loc}",
            f"evidence of {term} {loc}",
            f"chest x-ray showing {term} {loc}",
        ]
    else:
        templates = [
            f"{term}",
            f"localize {term}",
            f"detect {term} on chest x-ray",
            f"{term} {loc}",
            f"evidence of {term} {loc}",
            f"chest x-ray showing {term} {loc}",
        ]
    return " ".join(random.choice(templates).split())


# ----------------------------------------------------------------------------- split
def split_by_image(clean: pd.DataFrame, seed: int) -> dict[str, list[str]]:
    """75/15/10 split at image level, stratified by the rarest class present on each image."""
    counts = clean["class_id"].value_counts().to_dict()
    strat = (
        clean.assign(freq=clean["class_id"].map(counts))
        .sort_values("freq")
        .drop_duplicates("image_id")[["image_id", "class_id"]]
    )
    train_ids, temp_ids = train_test_split(
        strat["image_id"], test_size=0.25, stratify=strat["class_id"], random_state=seed
    )
    temp = strat[strat["image_id"].isin(temp_ids)]
    val_ids, test_ids = train_test_split(
        temp["image_id"], test_size=0.40, stratify=temp["class_id"], random_state=seed
    )
    splits = {"train": sorted(train_ids), "val": sorted(val_ids), "test": sorted(test_ids)}
    assert set(splits["train"]).isdisjoint(splits["val"])
    assert set(splits["train"]).isdisjoint(splits["test"])
    assert set(splits["val"]).isdisjoint(splits["test"])
    return splits


# ----------------------------------------------------------------------------- dataset
class CXRGroundingDataset(Dataset):
    """Yields (image, phrase tokens, box). ~30% of training items (70% for 'No finding' images) are
    hard negatives: a phrase for a class absent from the image, with has_box=0 and target class 14.
    Validation/test negatives are deterministic (every 3rd item)."""

    def __init__(
        self,
        df: pd.DataFrame,
        png_dir: Path,
        tokenizer: Any,
        present_classes: dict[str, set[int]],
        max_text_len: int,
        is_train: bool,
        neg_sample_prob: float = 0.30,
        with_loc: bool = True,
    ) -> None:
        self.df = df.reset_index(drop=True)
        self.png_dir = png_dir
        self.tokenizer = tokenizer
        self.present = present_classes
        self.max_text_len = max_text_len
        self.is_train = is_train
        self.neg_sample_prob = neg_sample_prob
        self.with_loc = with_loc

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, idx: int) -> dict[str, Any]:
        row = self.df.iloc[idx]
        img = cv2.imread(str(self.png_dir / f"{row['image_id']}.png"), cv2.IMREAD_GRAYSCALE)
        img = img.astype(np.float32) / 255.0

        absent = sorted(ABNORMAL_IDS - self.present.get(row["image_id"], {NO_FINDING}))
        if self.is_train:
            neg_prob = 0.70 if int(row["class_id"]) == NO_FINDING else self.neg_sample_prob
            use_neg = bool(absent) and random.random() < neg_prob
            wrong_cls = random.choice(absent) if use_neg else None
        else:
            use_neg = bool(absent) and idx % 3 == 0
            wrong_cls = absent[idx % len(absent)] if use_neg else None

        if use_neg:
            # A fake box only so the phrase can carry a natural location; the target stays "not found".
            rx = random.uniform(0.10, 0.55) if self.is_train else ((idx * 37) % 45 + 10) / 100.0
            ry = random.uniform(0.10, 0.55) if self.is_train else ((idx * 53) % 45 + 10) / 100.0
            wrong_row = {
                "class_id": wrong_cls,
                "has_box": 1.0,
                "x_min": rx,
                "y_min": ry,
                "x_max": min(rx + 0.25, 0.95),
                "y_max": min(ry + 0.25, 0.95),
            }
            phrase = build_prompt(wrong_row, augment=self.is_train, with_loc=self.with_loc)
            bbox = torch.zeros(4, dtype=torch.float32)
            has_box, target_cls = 0.0, NO_FINDING
        else:
            phrase = build_prompt(row, augment=self.is_train, with_loc=self.with_loc)
            bbox = torch.tensor([row["x_min"], row["y_min"], row["x_max"], row["y_max"]], dtype=torch.float32)
            has_box, target_cls = float(row["has_box"]), int(row["class_id"])

        if self.is_train:
            # Photometric jitter; no horizontal flip (left/right anatomy and prompts).
            img = np.clip(img * random.uniform(0.88, 1.12) + random.uniform(-0.06, 0.06), 0.0, 1.0)
            if random.random() < 0.50:
                img, bbox = _random_scale_shift(img, bbox, has_box)

        img_norm = (np.stack([img, img, img], axis=0) - IMAGENET_MEAN) / IMAGENET_STD
        tok = self.tokenizer(
            phrase, padding="max_length", truncation=True, max_length=self.max_text_len, return_tensors="pt"
        )
        return {
            "pixel_values": torch.from_numpy(img_norm.astype(np.float32)),
            "input_ids": tok["input_ids"].squeeze(0),
            "attention_mask": tok["attention_mask"].squeeze(0),
            "bbox": bbox,
            "has_box": torch.tensor(has_box, dtype=torch.float32),
            "class_id": torch.tensor(target_cls, dtype=torch.long),
            "phrase": phrase,
            "image_id": row["image_id"],
        }


def _random_scale_shift(
    img: np.ndarray, bbox: torch.Tensor, has_box: float
) -> tuple[np.ndarray, torch.Tensor]:
    """Scale (0.92-1.06) about the centre and shift (+-5%); the box is moved the same way.
    Skipped when it would squash a positive box below 2% of the image."""
    h, w = img.shape
    sc = random.uniform(0.92, 1.06)
    dx, dy = random.uniform(-0.05, 0.05), random.uniform(-0.05, 0.05)
    if has_box > 0.5:
        x1, y1, x2, y2 = bbox.tolist()
        nx1, nx2 = (float(np.clip(sc * (v - 0.5) + 0.5 + dx, 0.0, 1.0)) for v in (x1, x2))
        ny1, ny2 = (float(np.clip(sc * (v - 0.5) + 0.5 + dy, 0.0, 1.0)) for v in (y1, y2))
        if nx2 - nx1 <= 0.02 or ny2 - ny1 <= 0.02:
            return img, bbox
        bbox = torch.tensor([nx1, ny1, nx2, ny2], dtype=torch.float32)
    m = np.array(
        [[sc, 0.0, (1.0 - sc) * w * 0.5 + dx * w], [0.0, sc, (1.0 - sc) * h * 0.5 + dy * h]], np.float32
    )
    return cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=0.0), bbox


def make_train_sampler(train_df: pd.DataFrame, num_samples: int) -> WeightedRandomSampler:
    """Inverse square-root class frequency; class 14 gets the smallest weight (it already gets negatives)."""
    counts = train_df["class_id"].value_counts().to_dict()
    weights = {c: 1.0 / np.sqrt(n) for c, n in counts.items()}
    weights[NO_FINDING] = min(weights.values())
    sample_w = train_df["class_id"].map(weights).to_numpy(np.float64)
    return WeightedRandomSampler(torch.from_numpy(sample_w), num_samples=num_samples, replacement=True)
