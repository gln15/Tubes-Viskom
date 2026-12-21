from __future__ import annotations

import torch

from thoraxground.model import ThoraxGroundModel, box_zone


def test_box_zone_uses_patient_side():
    assert box_zone([0.1, 0.7, 0.3, 0.9]) == ("right", "lower")  # image left = patient right
    assert box_zone([0.6, 0.1, 0.9, 0.3]) == ("left", "upper")
    assert box_zone([0.4, 0.4, 0.6, 0.6]) == ("central", "mid")


def test_screening_batch_matches_one_phrase_at_a_time():
    """Encoding the image once and fusing it with N phrases must equal N separate forward passes."""
    torch.manual_seed(0)
    model = ThoraxGroundModel().eval()  # random weights; downloads only the text config
    img = torch.randn(1, 3, 256, 256)
    ids = torch.randint(1000, 2000, (3, 12))
    mask = torch.ones_like(ids)
    mask[1, 8:] = 0
    with torch.inference_mode():
        batched = model.ground_features(model.encode_image(img), ids, mask, return_attn=True)
        for i in range(3):
            single = model(img, ids[i : i + 1], mask[i : i + 1], return_attn=True)
            for b, s in zip(batched, single, strict=True):
                assert torch.allclose(b[i], s[0], atol=1e-5)
