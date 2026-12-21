"""ThoraxGround model architecture and checkpoint loader (inference-optimized)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import timm
import torch
import torch.nn as nn
from transformers import AutoConfig, AutoModel

DEFAULT_MODEL_CFG: dict[str, Any] = {
    "VISION_MODEL": "hf-hub:timm/densenet121.tv_in1k",
    "TEXT_MODEL": "nlpie/distil-biobert",
    "LATENT_DIM": 512,
    "NUM_HEADS": 8,
    "NUM_CLASSES": 15,
    "IMG_SIZE": 512,
    "MAX_TEXT_LEN": 48,
}

ID2CLASS: dict[int, str] = {
    0: "Aortic enlargement",
    1: "Atelectasis",
    2: "Calcification",
    3: "Cardiomegaly",
    4: "Consolidation",
    5: "ILD",
    6: "Infiltration",
    7: "Lung Opacity",
    8: "Nodule/Mass",
    9: "Other lesion",
    10: "Pleural effusion",
    11: "Pleural thickening",
    12: "Pneumothorax",
    13: "Pulmonary fibrosis",
    14: "No finding",
}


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


def box_zone(bbox: tuple[float, float, float, float] | list[float]) -> tuple[str, str]:
    """(side, zone) of a normalized xyxy box centre, in PATIENT terms: image left = patient right."""
    x1, y1, x2, y2 = bbox
    cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    side = "right" if cx < 0.45 else ("left" if cx > 0.55 else "central")
    zone = "upper" if cy < 0.38 else ("lower" if cy > 0.65 else "mid")
    return side, zone


def build_2d_sincos_pos_embed(h: int, w: int, dim: int, device: torch.device) -> torch.Tensor:
    """Create 2D Sine-Cosine Positional Encoding of shape [1, H*W, dim]."""
    if dim % 4 != 0:
        raise ValueError("LATENT_DIM must be divisible by 4 for 2D Sin-Cos PosEnc.")
    half = dim // 2
    omega = 1.0 / (10000 ** (torch.arange(0, half, 2, device=device).float() / half))
    grid_y, grid_x = torch.meshgrid(
        torch.arange(h, device=device).float(),
        torch.arange(w, device=device).float(),
        indexing="ij",
    )
    out_y = grid_y.reshape(-1, 1) * omega.unsqueeze(0)
    out_x = grid_x.reshape(-1, 1) * omega.unsqueeze(0)
    pos = torch.cat(
        [torch.sin(out_y), torch.cos(out_y), torch.sin(out_x), torch.cos(out_x)],
        dim=1,
    )
    return pos.unsqueeze(0)


class ThoraxGroundModel(nn.Module):
    """Cross-Modal Intermediate Fusion for Chest X-Ray Visual Grounding.

    Architecture:
    DenseNet-121 (Visual) + DistilBioBERT (Text) -> Latent Projection (512) ->
    2D PosEnc -> Multi-Head Cross-Attention -> Spatial Refine ->
    2D Soft-Argmax + Explicit Visual-Text Alignment -> Grounding Head (BBox, Conf, 15 Classes).
    """

    def __init__(
        self,
        cfg: dict[str, Any] | None = None,
        pretrained_backbones: bool = False,
    ) -> None:
        super().__init__()
        merged_cfg = {**DEFAULT_MODEL_CFG, **(cfg or {})}
        d = int(merged_cfg["LATENT_DIM"])

        # 1. Visual Encoder: DenseNet-121 (skip remote weight download when pretrained_backbones=False)
        vision_name = str(merged_cfg["VISION_MODEL"])
        if not pretrained_backbones and "densenet121" in vision_name:
            vision_name = "densenet121"
        self.vision_encoder = timm.create_model(
            vision_name,
            pretrained=pretrained_backbones,
            num_classes=0,
            global_pool="",
        )
        v_dim = int(self.vision_encoder.num_features)  # 1024

        # 2. Text Encoder: DistilBioBERT (build from lightweight config when loading trained checkpoint)
        text_name = str(merged_cfg["TEXT_MODEL"])
        if pretrained_backbones:
            self.text_encoder = AutoModel.from_pretrained(text_name)
        else:
            text_cfg = AutoConfig.from_pretrained(text_name)
            self.text_encoder = AutoModel.from_config(text_cfg)
        t_dim = int(self.text_encoder.config.hidden_size)  # 768

        # 3. Shared latent projections (D=512)
        self.vision_proj = nn.Sequential(
            nn.Conv2d(v_dim, d, kernel_size=1, bias=False),
            nn.BatchNorm2d(d),
            nn.GELU(),
        )
        self.text_proj = nn.Sequential(
            nn.Linear(t_dim, d),
            nn.LayerNorm(d),
            nn.GELU(),
        )

        # 4. Multi-Head Cross-Attention + FFN (Visual Query, Text Key & Value)
        self.cross_attn = nn.MultiheadAttention(
            embed_dim=d,
            num_heads=int(merged_cfg["NUM_HEADS"]),
            dropout=0.1,
            batch_first=True,
        )
        self.norm1 = nn.LayerNorm(d)
        self.ffn = nn.Sequential(
            nn.Linear(d, d * 2),
            nn.GELU(),
            nn.Dropout(0.1),
            nn.Linear(d * 2, d),
        )
        self.norm2 = nn.LayerNorm(d)

        # 5. Spatial refinement & attention map (16x16)
        self.spatial_refine = nn.Sequential(
            nn.Conv2d(d, d, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(d),
            nn.ReLU(inplace=False),
        )
        self.spatial_attn = nn.Conv2d(d, 1, kernel_size=1)

        # 6. Grounding Head with Explicit Visual-Text Alignment [v, t, v*t] -> 3*d = 1536
        self.shared_head = nn.Sequential(
            nn.Linear(d * 3, 256),
            nn.LayerNorm(256),
            nn.GELU(),
            nn.Dropout(0.3),
        )
        self.bbox_head = nn.Linear(256, 4)
        self.conf_head = nn.Linear(256, 1)
        self.cls_head = nn.Linear(256, int(merged_cfg["NUM_CLASSES"]))

        self.last_attn_map: torch.Tensor | None = None
        # Non-persistent caches to avoid recomputing static 2D grids on every request
        self._pos_cache: dict[tuple[int, int, str], torch.Tensor] = {}
        self._grid_cache: dict[tuple[int, int, str], tuple[torch.Tensor, torch.Tensor]] = {}

    def set_unfreeze_stage(self, stage: int) -> None:
        """Progressive unfreezing (training only).

        Stage 1: both backbones frozen. Stage 2: DenseNet denseblock4/norm5/transition3 and
        DistilBioBERT layers 4-5. Stage 3: additionally denseblock3/transition2 and layers 2-3.
        """
        self.vision_encoder.requires_grad_(False)
        self.text_encoder.requires_grad_(False)
        vision_keys = {2: ("denseblock4", "norm5", "transition3"), 3: ("denseblock3", "transition2")}
        text_layers = {2: (4, 5), 3: (2, 3)}
        for s in range(2, stage + 1):
            for name, p in self.vision_encoder.named_parameters():
                if any(k in name for k in vision_keys[s]):
                    p.requires_grad = True
            for name, p in self.text_encoder.named_parameters():
                if any(f"layer.{i}." in name for i in text_layers[s]):
                    p.requires_grad = True

    def _get_pos_embed(self, h: int, w: int, dim: int, device: torch.device) -> torch.Tensor:
        key = (h, w, str(device))
        pos = self._pos_cache.get(key)
        if pos is None:
            pos = build_2d_sincos_pos_embed(h, w, dim, device)
            self._pos_cache[key] = pos
        return pos

    def _get_coord_grids(self, h: int, w: int, device: torch.device) -> tuple[torch.Tensor, torch.Tensor]:
        key = (h, w, str(device))
        grids = self._grid_cache.get(key)
        if grids is None:
            gy = (torch.arange(h, device=device).float() + 0.5) / h
            gx = (torch.arange(w, device=device).float() + 0.5) / w
            grid_y, grid_x = torch.meshgrid(gy, gx, indexing="ij")
            grids = (grid_x.reshape(1, 1, -1), grid_y.reshape(1, 1, -1))
            self._grid_cache[key] = grids
        return grids

    def encode_image(self, pixel_values: torch.Tensor) -> torch.Tensor:
        """Visual branch: [B, 3, 512, 512] -> [B, 512, 16, 16]."""
        return self.vision_proj(self.vision_encoder(pixel_values))

    def forward(
        self,
        pixel_values: torch.Tensor,
        input_ids: torch.Tensor,
        attention_mask: torch.Tensor,
        return_attn: bool = False,
    ) -> tuple[torch.Tensor, ...]:
        return self.ground_features(self.encode_image(pixel_values), input_ids, attention_mask, return_attn)

    def ground_features(
        self,
        v_feat: torch.Tensor,
        input_ids: torch.Tensor,
        attention_mask: torch.Tensor,
        return_attn: bool = False,
    ) -> tuple[torch.Tensor, ...]:
        """Fusion + heads on encoded image features. One image ([1, ...]) is shared by every phrase."""
        if v_feat.shape[0] == 1 and input_ids.shape[0] > 1:
            v_feat = v_feat.expand(input_ids.shape[0], -1, -1, -1)
        b, d, h, w = v_feat.shape
        pos_2d = self._get_pos_embed(h, w, d, v_feat.device).to(dtype=v_feat.dtype)
        v_tokens = v_feat.flatten(2).transpose(1, 2) + pos_2d  # [B, 256, 512]

        # Text branch: [B, L] -> [B, L, 512]
        t_hidden = self.text_encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        t_tokens = self.text_proj(t_hidden)

        # Multi-Head Cross-Attention (ignore [PAD] tokens)
        key_pad_mask = attention_mask == 0
        attn_out, _ = self.cross_attn(
            query=v_tokens,
            key=t_tokens,
            value=t_tokens,
            key_padding_mask=key_pad_mask,
            need_weights=False,
        )
        fused = self.norm1(v_tokens + attn_out)
        fused = self.norm2(fused + self.ffn(fused))

        # Spatial Attention Pooling
        spatial_map = self.spatial_refine(fused.transpose(1, 2).reshape(b, d, h, w))
        attn_w = torch.softmax(self.spatial_attn(spatial_map).flatten(2), dim=-1)  # [B, 1, 256]
        attn_map = attn_w.reshape(b, h, w)
        self.last_attn_map = attn_map

        # Differentiable 2D Soft-Argmax for box center
        grid_x, grid_y = self._get_coord_grids(h, w, spatial_map.device)
        grid_x = grid_x.to(dtype=attn_w.dtype)
        grid_y = grid_y.to(dtype=attn_w.dtype)
        cx_attn = (attn_w * grid_x).sum(dim=-1).squeeze(-1)
        cy_attn = (attn_w * grid_y).sum(dim=-1).squeeze(-1)

        # Explicit Visual-Text Alignment
        v_pooled = (spatial_map.flatten(2) * attn_w).sum(dim=-1)  # [B, 512]
        t_mask = attention_mask.unsqueeze(-1).to(dtype=t_tokens.dtype)
        t_pooled = (t_tokens * t_mask).sum(dim=1) / t_mask.sum(dim=1).clamp(min=1.0)
        joint_feat = torch.cat([v_pooled, t_pooled, v_pooled * t_pooled], dim=-1)  # [B, 1536]

        # Grounding Head
        feat = self.shared_head(joint_feat)
        raw_box = self.bbox_head(feat)
        dx, dy = (torch.tanh(raw_box[:, :2]) * 0.05).unbind(dim=-1)
        bw, bh = torch.sigmoid(raw_box[:, 2:]).unbind(dim=-1)
        cx = (cx_attn + dx).clamp(0.0, 1.0)
        cy = (cy_attn + dy).clamp(0.0, 1.0)

        x1 = (cx - 0.5 * bw).clamp(0.0, 1.0 - 1e-4)
        y1 = (cy - 0.5 * bh).clamp(0.0, 1.0 - 1e-4)
        x2 = torch.maximum((cx + 0.5 * bw).clamp(0.0, 1.0), x1 + 1e-4)
        y2 = torch.maximum((cy + 0.5 * bh).clamp(0.0, 1.0), y1 + 1e-4)
        pred_bbox = torch.stack([x1, y1, x2, y2], dim=-1)

        pred_conf = self.conf_head(feat).squeeze(-1)
        pred_cls = self.cls_head(feat)

        if return_attn:
            return pred_bbox, pred_conf, pred_cls, attn_map
        return pred_bbox, pred_conf, pred_cls


def load_thoraxground_checkpoint(
    ckpt_path: str | Path,
    device: str | torch.device | None = None,
) -> tuple[ThoraxGroundModel, dict[int, str], dict[str, Any]]:
    """Load a trained ThoraxGround checkpoint cleanly for inference (strict=True, eval mode)."""
    ckpt_file = Path(ckpt_path)
    if not ckpt_file.exists():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_file}")

    target_device = (
        torch.device(device)
        if device is not None
        else torch.device("cuda" if torch.cuda.is_available() else "cpu")
    )

    ckpt = torch.load(ckpt_file, map_location=target_device, weights_only=False)
    if isinstance(ckpt, dict) and "model_state_dict" in ckpt:
        state_dict = ckpt["model_state_dict"]
        raw_cfg = ckpt.get("config", {})
        raw_id2class = ckpt.get("id2class", ID2CLASS)
        id2class = {int(k): str(v) for k, v in raw_id2class.items()}
        meta = {
            "epoch": ckpt.get("epoch"),
            "best_score": ckpt.get("best_score"),
            "val_metrics": ckpt.get("val_metrics"),
            "calibrated_conf_threshold": ckpt.get("calibrated_conf_threshold"),
        }
    else:
        state_dict = ckpt
        raw_cfg = {}
        id2class = dict(ID2CLASS)
        meta = {}

    model_cfg = {
        **DEFAULT_MODEL_CFG,
        **{k: v for k, v in raw_cfg.items() if k in DEFAULT_MODEL_CFG},
    }

    model = ThoraxGroundModel(cfg=model_cfg, pretrained_backbones=False)
    model.load_state_dict(state_dict, strict=True)
    model.to(target_device).eval()
    model.requires_grad_(False)
    return model, id2class, meta
