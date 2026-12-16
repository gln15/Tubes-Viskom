"""End-to-end smoke run of thoraxground.train on a tiny synthetic VinBigData-shaped dataset (CPU).

Downloads the pretrained backbones on first run. Run with THORAXGROUND_SLOW=1.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, SecondaryCaptureImageStorage, generate_uid

from thoraxground.model import load_thoraxground_checkpoint
from thoraxground.train import TrainConfig, run

pytestmark = pytest.mark.skipif(os.environ.get("THORAXGROUND_SLOW") != "1", reason="set THORAXGROUND_SLOW=1")


def write_dicom(path: Path, rng: np.random.Generator, h: int = 300, w: int = 260) -> None:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = SecondaryCaptureImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = meta.MediaStorageSOPClassUID, meta.MediaStorageSOPInstanceUID
    ds.Rows, ds.Columns = h, w
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    ds.PixelData = rng.integers(0, 4096, (h, w), dtype=np.uint16).tobytes()
    ds.save_as(path, enforce_file_format=True)


def test_training_smoke(tmp_path: Path):
    rng = np.random.default_rng(0)
    data_dir = tmp_path / "vinbig"
    (data_dir / "train").mkdir(parents=True)
    rows = []
    for i in range(48):
        img_id = f"img{i:03d}"
        write_dicom(data_dir / "train" / f"{img_id}.dicom", rng)
        cls = [0, 3, 10, 14][i % 4]
        for rad in ("R1", "R2"):
            if cls == 14:
                rows.append([img_id, "No finding", 14, rad, np.nan, np.nan, np.nan, np.nan])
            else:
                x, y = rng.uniform(20, 120), rng.uniform(20, 150)
                rows.append([img_id, "x", cls, rad, x, y, x + 100, y + 100])
    cols = ["image_id", "class_name", "class_id", "rad_id", "x_min", "y_min", "x_max", "y_max"]
    pd.DataFrame(rows, columns=cols).to_csv(data_dir / "train.csv", index=False)

    cfg = TrainConfig(
        epochs=2,
        batch_size=4,
        samples_per_epoch=8,
        num_workers=0,
        unfreeze_stage2_epoch=2,
        unfreeze_stage3_epoch=3,
        no_finding_keep=12,
    )
    metrics = run(data_dir, tmp_path / "work", "smoke", cfg)

    run_dir = tmp_path / "work" / "runs" / "smoke"
    for f in (
        "metrics.json",
        "config.yaml",
        "history.csv",
        "splits/train.csv",
        "training_curves.png",
        "confusion_matrix_test.png",
        "best_thoraxground.pt",
    ):
        assert (run_dir / f).exists(), f
    saved = json.loads((run_dir / "metrics.json").read_text())
    assert saved["epochs_run"] == 2 and 0.0 <= saved["test"]["miou"] <= 1.0
    assert 0.05 <= metrics["calibrated_conf_threshold"] <= 0.95
    # The checkpoint loads in the inference service's loader (strict).
    model, id2class, meta = load_thoraxground_checkpoint(run_dir / "best_thoraxground.pt", device="cpu")
    assert id2class[14] == "No finding" and meta["epoch"] in (1, 2)
