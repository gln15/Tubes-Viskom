from __future__ import annotations

import random

import numpy as np
import pandas as pd
import pytest
import torch

from thoraxground import data as D
from thoraxground.train import attention_in_box_loss


def test_scale_shift_moves_box_with_image():
    """Round trip: the transformed box must still frame the transformed bright square."""
    random.seed(0)
    img = np.zeros((512, 512), np.float32)
    img[200:300, 100:220] = 1.0
    box = torch.tensor([100 / 512, 200 / 512, 220 / 512, 300 / 512])
    for _ in range(20):
        out, nb = D._random_scale_shift(img, box.clone(), has_box=1.0)
        ys, xs = np.nonzero(out > 0.5)
        found = torch.tensor([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]) / 512
        assert torch.allclose(nb, found.float(), atol=3 / 512), (nb, found)


def test_spatial_phrase_follows_pa_convention():
    left_of_image = {"class_id": 10, "has_box": 1.0, "x_min": 0.1, "x_max": 0.3, "y_min": 0.7, "y_max": 0.9}
    assert D.spatial_phrase(left_of_image) == "in the right lower lung zone"  # image left = patient right
    assert D.spatial_phrase({**left_of_image, "class_id": 3}) == ""  # cardiomegaly is central


def test_prompt_without_location():
    row = {"class_id": 10, "has_box": 1.0, "x_min": 0.1, "x_max": 0.3, "y_min": 0.7, "y_max": 0.9}
    assert D.build_prompt(row) == "pleural effusion in the right lower lung zone"
    assert D.build_prompt(row, with_loc=False) == "pleural effusion"


def test_fuse_boxes_merges_overlapping_radiologists():
    df = pd.DataFrame(
        {
            "image_id": ["a"] * 3,
            "class_id": [10, 10, 10],
            "rad_id": ["R1", "R2", "R3"],
            "x_min": [0.10, 0.12, 0.70],
            "y_min": [0.50, 0.52, 0.10],
            "x_max": [0.30, 0.32, 0.90],
            "y_max": [0.80, 0.82, 0.30],
        }
    )
    rows = D.fuse_boxes(df, iou_thr=0.4)
    assert len(rows) == 2
    merged = next(r for r in rows if r["rad_consensus"] > 0.5)
    assert merged["x_min"] == pytest.approx(0.11)


def test_attention_loss_lower_when_attention_inside_box():
    box = torch.tensor([[0.0, 0.0, 0.5, 0.5]])
    inside = torch.zeros(1, 16, 16)
    inside[0, 2, 2] = 1.0
    outside = torch.zeros(1, 16, 16)
    outside[0, 14, 14] = 1.0
    assert attention_in_box_loss(inside, box) < 1e-4
    assert attention_in_box_loss(outside, box) > 5.0
