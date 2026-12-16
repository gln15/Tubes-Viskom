"""Train and evaluate ThoraxGround (ported from the team's Training2 notebook).

    python -m thoraxground.train --data-dir /kaggle/input/vinbigdata-chest-xray-abnormalities-detection \
        --work-dir /kaggle/working --run-id training3

Writes runs/<run_id>/{config.yaml, metrics.json, history.csv, splits/*.csv, *.png} and the best
checkpoint (loadable by thoraxground.model.load_thoraxground_checkpoint).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
import yaml
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from torch.utils.data import DataLoader
from torchvision.ops import generalized_box_iou_loss
from transformers import AutoTokenizer

from thoraxground import data as D
from thoraxground.model import DEFAULT_MODEL_CFG, ID2CLASS, ThoraxGroundModel


@dataclass
class TrainConfig:
    seed: int = 42
    img_size: int = 512
    no_finding_keep: int = 1200
    wbf_iou_thr: float = 0.40
    max_text_len: int = 48
    batch_size: int = 32
    num_workers: int = min(4, os.cpu_count() or 2)
    samples_per_epoch: int = 12000
    neg_sample_prob: float = 0.30
    epochs: int = 12
    unfreeze_stage2_epoch: int = 3
    unfreeze_stage3_epoch: int = 6
    lr_head: float = 3e-4
    lr_vision: float = 3e-5
    lr_text: float = 2e-5
    weight_decay: float = 2e-2
    early_stop_patience: int = 5
    grad_clip: float = 1.0
    w_ce: float = 1.0
    w_l1: float = 5.0
    w_giou: float = 2.5
    w_conf: float = 2.5
    w_attn: float = 1.0
    max_images: int | None = None  # debug: limit images per split (smoke tests)


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


# ----------------------------------------------------------------------------- loss & metrics
def pairwise_iou(b1: torch.Tensor, b2: torch.Tensor) -> torch.Tensor:
    x1 = torch.maximum(b1[:, 0], b2[:, 0])
    y1 = torch.maximum(b1[:, 1], b2[:, 1])
    x2 = torch.minimum(b1[:, 2], b2[:, 2])
    y2 = torch.minimum(b1[:, 3], b2[:, 3])
    inter = (x2 - x1).clamp(min=0) * (y2 - y1).clamp(min=0)
    a1 = (b1[:, 2] - b1[:, 0]).clamp(min=0) * (b1[:, 3] - b1[:, 1]).clamp(min=0)
    a2 = (b2[:, 2] - b2[:, 0]).clamp(min=0) * (b2[:, 3] - b2[:, 1]).clamp(min=0)
    return inter / (a1 + a2 - inter + 1e-6)


def attention_in_box_loss(attn_map: torch.Tensor, boxes: torch.Tensor) -> torch.Tensor:
    """-log(attention mass inside the GT box), with half a cell of tolerance. attn_map: [N, h, w]."""
    _, hh, ww = attn_map.shape
    gy = ((torch.arange(hh, device=attn_map.device).float() + 0.5) / hh).view(1, hh, 1)
    gx = ((torch.arange(ww, device=attn_map.device).float() + 0.5) / ww).view(1, 1, ww)
    b = boxes.view(-1, 4, 1, 1)
    in_x = (gx >= b[:, 0] - 0.5 / ww) & (gx <= b[:, 2] + 0.5 / ww)
    in_y = (gy >= b[:, 1] - 0.5 / hh) & (gy <= b[:, 3] + 0.5 / hh)
    mask = (in_x & in_y).float()
    valid = mask.sum(dim=(1, 2)) > 0
    if not valid.any():
        return attn_map.sum() * 0.0
    mass = (attn_map[valid].float() * mask[valid]).sum(dim=(1, 2)).clamp(min=1e-6, max=1.0)
    return -torch.log(mass).mean()


def multitask_loss(
    cfg: TrainConfig, out: tuple[torch.Tensor, ...], batch: dict[str, torch.Tensor]
) -> tuple[torch.Tensor, dict[str, float]]:
    p_box, p_conf, p_cls, attn = out
    gt_box, has_box, cls_id = batch["bbox"], batch["has_box"], batch["class_id"]
    loss_ce = F.cross_entropy(p_cls.float(), cls_id, label_smoothing=0.05)
    loss_conf = F.binary_cross_entropy_with_logits(p_conf.float(), has_box)
    pos = has_box > 0.5
    zero = p_box.sum() * 0.0
    loss_l1 = loss_giou = loss_attn = zero
    if pos.any():
        pb, tb = p_box[pos].float(), gt_box[pos].float()
        loss_l1 = F.smooth_l1_loss(pb, tb, beta=0.05)
        loss_giou = generalized_box_iou_loss(pb, tb, reduction="mean")
        loss_attn = attention_in_box_loss(attn[pos], tb)
    total = (
        cfg.w_ce * loss_ce
        + cfg.w_l1 * loss_l1
        + cfg.w_giou * loss_giou
        + cfg.w_conf * loss_conf
        + cfg.w_attn * loss_attn
    )
    parts = {
        "ce": loss_ce.item(),
        "l1": loss_l1.item(),
        "giou": loss_giou.item(),
        "conf": loss_conf.item(),
        "attn": loss_attn.item(),
    }
    return total, parts


def to_device(batch: dict[str, Any], device: torch.device) -> dict[str, Any]:
    return {k: v.to(device, non_blocking=True) if torch.is_tensor(v) else v for k, v in batch.items()}


@torch.no_grad()
def evaluate(
    model: ThoraxGroundModel, loader: DataLoader, cfg: TrainConfig, device: torch.device
) -> dict[str, Any]:
    """Loss, class metrics, box IoU on positives, negative rejection, and the raw outputs needed for
    threshold calibration and the pointing game."""
    model.eval()
    use_amp = device.type == "cuda"
    total, n = 0.0, 0
    y_true, y_pred, ious, conf, has_box, p_nofind, pg_hits = [], [], [], [], [], [], []
    for batch in loader:
        b = to_device(batch, device)
        with torch.amp.autocast("cuda", enabled=use_amp):
            out = model(b["pixel_values"], b["input_ids"], b["attention_mask"], return_attn=True)
            loss, _ = multitask_loss(cfg, out, b)
        p_box, p_conf, p_cls, attn = out
        total += loss.item()
        n += 1
        probs = torch.softmax(p_cls.float(), dim=-1)
        y_true += b["class_id"].tolist()
        y_pred += probs.argmax(-1).tolist()
        conf += torch.sigmoid(p_conf.float()).tolist()
        has_box += b["has_box"].tolist()
        p_nofind += probs[:, D.NO_FINDING].tolist()
        pos = b["has_box"] > 0.5
        if pos.any():
            ious += pairwise_iou(p_box[pos].float(), b["bbox"][pos].float()).tolist()
            # Pointing game: is the attention peak inside the GT box?
            a = attn[pos].float()
            hh, ww = a.shape[1:]
            peak = a.flatten(1).argmax(-1)
            px = ((peak % ww).float() + 0.5) / ww
            py = ((peak // ww).float() + 0.5) / hh
            gt = b["bbox"][pos]
            pg_hits += ((px >= gt[:, 0]) & (px <= gt[:, 2]) & (py >= gt[:, 1]) & (py <= gt[:, 3])).tolist()

    prec, rec, f1, _ = precision_recall_fscore_support(y_true, y_pred, average="macro", zero_division=0)
    conf_a, hb = np.array(conf), np.array(has_box)
    neg = hb < 0.5
    return {
        "loss": total / max(n, 1),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision_macro": float(prec),
        "recall_macro": float(rec),
        "f1_macro": float(f1),
        "miou": float(np.mean(ious)) if ious else 0.0,
        "acc_iou30": float(np.mean(np.array(ious) >= 0.3)) if ious else 0.0,
        "acc_iou50": float(np.mean(np.array(ious) >= 0.5)) if ious else 0.0,
        "pointing_game": float(np.mean(pg_hits)) if pg_hits else 0.0,
        "nrr": float(np.mean(conf_a[neg] < 0.5)) if neg.any() else 0.0,
        "neg_conf_mean": float(conf_a[neg].mean()) if neg.any() else 0.0,
        "n_items": len(y_true),
        "n_positive": int((~neg).sum()),
        "_y_true": y_true,
        "_y_pred": y_pred,
        "_conf": conf_a,
        "_has_box": hb,
        "_p_nofind": np.array(p_nofind),
        "_y_pred_arr": np.array(y_pred),
    }


def detection_metrics(m: dict[str, Any], conf_thr: float, nofind_thr: float = 0.5) -> dict[str, float]:
    """'Finding present' decision exactly as the API makes it: conf >= thr, class != 14, P(14) < 0.5."""
    pred = (m["_conf"] >= conf_thr) & (m["_y_pred_arr"] != D.NO_FINDING) & (m["_p_nofind"] < nofind_thr)
    true = m["_has_box"] > 0.5
    tp = float((pred & true).sum())
    fp = float((pred & ~true).sum())
    fn = float((~pred & true).sum())
    tn = float((~pred & ~true).sum())
    sens = tp / max(tp + fn, 1)
    spec = tn / max(tn + fp, 1)
    prec = tp / max(tp + fp, 1)
    return {
        "threshold": conf_thr,
        "sensitivity": sens,
        "specificity": spec,
        "precision": prec,
        "f1": 2 * prec * sens / max(prec + sens, 1e-9),
        "balanced_accuracy": (sens + spec) / 2,
    }


def calibrate_threshold(val_m: dict[str, Any]) -> float:
    """Pick the confidence threshold with the best balanced accuracy on VALIDATION only."""
    grid = np.round(np.arange(0.05, 0.96, 0.05), 2)
    return float(max(grid, key=lambda t: detection_metrics(val_m, float(t))["balanced_accuracy"]))


def public(m: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in m.items() if not k.startswith("_")}


# ----------------------------------------------------------------------------- training
def run(data_dir: Path, work_dir: Path, run_id: str, cfg: TrainConfig) -> dict[str, Any]:
    seed_everything(cfg.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    run_dir = work_dir / "runs" / run_id
    (run_dir / "splits").mkdir(parents=True, exist_ok=True)
    png_dir = work_dir / f"png_{cfg.img_size}" / "train"
    t_start = time.time()

    # 1. Data
    raw = pd.read_csv(data_dir / "train.csv")
    abnormal_df, nofind_df = D.select_images(raw, cfg.no_finding_keep, cfg.seed)
    ids = sorted(set(abnormal_df["image_id"]) | set(nofind_df["image_id"]))
    if cfg.max_images:
        ids = ids[: cfg.max_images]
        abnormal_df = abnormal_df[abnormal_df["image_id"].isin(ids)]
        nofind_df = nofind_df[nofind_df["image_id"].isin(ids)]
    dim_df = D.convert_dicoms(ids, data_dir / "train", png_dir, cfg.img_size, max(1, cfg.num_workers * 2))
    print(f"[data] {len(ids)} images converted in {time.time() - t_start:.0f}s", flush=True)
    clean = D.build_clean_df(abnormal_df, nofind_df, dim_df, cfg.wbf_iou_thr)
    splits = D.split_by_image(clean, cfg.seed)
    for name, s in splits.items():
        pd.Series(s, name="image_id").to_csv(run_dir / "splits" / f"{name}.csv", index=False)
    present = clean.groupby("image_id")["class_id"].apply(set).to_dict()
    dfs = {k: clean[clean["image_id"].isin(v)].reset_index(drop=True) for k, v in splits.items()}
    print(
        "[data] rows:",
        {k: len(v) for k, v in dfs.items()},
        "images:",
        {k: len(v) for k, v in splits.items()},
        flush=True,
    )

    tokenizer = AutoTokenizer.from_pretrained(DEFAULT_MODEL_CFG["TEXT_MODEL"])

    def ds(split: str, train: bool, with_loc: bool = True) -> D.CXRGroundingDataset:
        return D.CXRGroundingDataset(
            dfs[split],
            png_dir,
            tokenizer,
            present,
            cfg.max_text_len,
            is_train=train,
            neg_sample_prob=cfg.neg_sample_prob,
            with_loc=with_loc,
        )

    lk = {
        "batch_size": cfg.batch_size,
        "num_workers": cfg.num_workers,
        "pin_memory": device.type == "cuda",
        "persistent_workers": cfg.num_workers > 0,
    }
    train_loader = DataLoader(
        ds("train", True),
        sampler=D.make_train_sampler(dfs["train"], cfg.samples_per_epoch),
        drop_last=True,
        **lk,
    )
    val_loader = DataLoader(ds("val", False), shuffle=False, **lk)

    # 2. Model & optimiser
    model = ThoraxGroundModel(pretrained_backbones=True).to(device)
    head = [p for n, p in model.named_parameters() if not n.startswith(("vision_encoder.", "text_encoder."))]
    opt = torch.optim.AdamW(
        [
            {"params": head, "lr": cfg.lr_head},
            {"params": model.vision_encoder.parameters(), "lr": cfg.lr_vision},
            {"params": model.text_encoder.parameters(), "lr": cfg.lr_text},
        ],
        weight_decay=cfg.weight_decay,
    )
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=cfg.epochs, eta_min=1e-6)
    use_amp = device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    ckpt_path = run_dir / "best_thoraxground.pt"

    history, best_score, best_epoch, no_improve, stage = [], -1.0, 0, 0, 0
    for epoch in range(1, cfg.epochs + 1):
        t0 = time.time()
        target = 1 if epoch < cfg.unfreeze_stage2_epoch else (2 if epoch < cfg.unfreeze_stage3_epoch else 3)
        if target != stage:
            stage = target
            model.set_unfreeze_stage(stage)
            no_improve = 0
            trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
            print(f"[unfreeze] stage {stage}: {trainable:,} trainable params", flush=True)

        model.train()
        sums = {"loss": 0.0, "ce": 0.0, "l1": 0.0, "giou": 0.0, "conf": 0.0, "attn": 0.0}
        for batch in train_loader:
            b = to_device(batch, device)
            opt.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=use_amp):
                out = model(b["pixel_values"], b["input_ids"], b["attention_mask"], return_attn=True)
                loss, parts = multitask_loss(cfg, out, b)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(model.parameters(), cfg.grad_clip)
            scaler.step(opt)
            scaler.update()
            sums["loss"] += loss.item()
            for k, v in parts.items():
                sums[k] += v
        nb = max(len(train_loader), 1)

        val = evaluate(model, val_loader, cfg, device)
        val_score = 0.5 * val["miou"] + 0.3 * val["f1_macro"] + 0.2 * val["nrr"]
        sched.step()
        row = {
            "epoch": epoch,
            "stage": stage,
            "time_sec": round(time.time() - t0, 1),
            "lr_head": opt.param_groups[0]["lr"],
            **{f"train_{k}": v / nb for k, v in sums.items()},
            **{f"val_{k}": v for k, v in public(val).items()},
            "val_score": val_score,
        }
        history.append(row)
        pd.DataFrame(history).to_csv(run_dir / "history.csv", index=False)
        print(
            f"Epoch {epoch:02d}/{cfg.epochs} [S{stage}] ({row['time_sec']}s) | "
            f"TrLoss {row['train_loss']:.4f} | "
            f"ValLoss {val['loss']:.4f} | Acc {val['accuracy']:.3f} | F1 {val['f1_macro']:.3f} | "
            f"mIoU {val['miou']:.4f} (Acc@0.5 {val['acc_iou50']:.3f}) | PG {val['pointing_game']:.3f} | "
            f"NRR {val['nrr']:.3f} | score {val_score:.4f}",
            flush=True,
        )

        if val_score > best_score:
            best_score, best_epoch, no_improve = val_score, epoch, 0
            torch.save(
                {
                    "epoch": epoch,
                    "model_state_dict": model.state_dict(),
                    "best_score": best_score,
                    "val_metrics": public(val),
                    "id2class": ID2CLASS,
                    "config": {
                        **DEFAULT_MODEL_CFG,
                        "IMG_SIZE": cfg.img_size,
                        "MAX_TEXT_LEN": cfg.max_text_len,
                    },
                    "train_config": asdict(cfg),
                },
                ckpt_path,
            )
            print(f"  -> best checkpoint saved (val_score={best_score:.4f})", flush=True)
        else:
            no_improve += 1
            if no_improve >= cfg.early_stop_patience:
                print(f"Early stopping at epoch {epoch}", flush=True)
                break

    # 3. Final evaluation with the best checkpoint
    ckpt = torch.load(ckpt_path, map_location=device, weights_only=False)
    model.load_state_dict(ckpt["model_state_dict"])
    val = evaluate(model, val_loader, cfg, device)
    thr = calibrate_threshold(val)
    test = evaluate(model, DataLoader(ds("test", False), shuffle=False, **lk), cfg, device)
    test_noloc = evaluate(
        model, DataLoader(ds("test", False, with_loc=False), shuffle=False, **lk), cfg, device
    )
    ckpt["calibrated_conf_threshold"] = thr
    torch.save(ckpt, ckpt_path)

    metrics = {
        "run_id": run_id,
        "best_epoch": best_epoch,
        "best_val_score": best_score,
        "epochs_run": len(history),
        "device": torch.cuda.get_device_name(0) if device.type == "cuda" else "cpu",
        "total_time_min": round((time.time() - t_start) / 60, 1),
        "calibrated_conf_threshold": thr,
        "val": public(val),
        "val_detection": detection_metrics(val, thr),
        "test": public(test),
        "test_detection": detection_metrics(test, thr),
        "test_detection_at_0.50": detection_metrics(test, 0.50),
        "test_no_location_in_prompt": public(test_noloc),
        "test_no_location_detection": detection_metrics(test_noloc, thr),
        "test_confusion_matrix": confusion_matrix(
            test["_y_true"], test["_y_pred"], labels=list(range(15))
        ).tolist(),
    }
    (run_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    (run_dir / "config.yaml").write_text(
        yaml.safe_dump({"run_id": run_id, "data_dir": str(data_dir), **asdict(cfg)})
    )
    save_plots(pd.DataFrame(history), metrics["test_confusion_matrix"], run_dir)
    print(
        json.dumps({k: v for k, v in metrics.items() if k != "test_confusion_matrix"}, indent=2), flush=True
    )
    return metrics


def save_plots(hist: pd.DataFrame, cm: list[list[int]], run_dir: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(13, 4.5))
    ax[0].plot(hist["epoch"], hist["train_loss"], marker="o", label="Train loss")
    ax[0].plot(hist["epoch"], hist["val_loss"], marker="s", label="Val loss")
    ax[0].set_xlabel("Epoch")
    ax[0].set_title("Loss")
    ax[0].legend()
    for col, label in (
        ("val_miou", "mIoU"),
        ("val_f1_macro", "Macro F1"),
        ("val_pointing_game", "Pointing game"),
        ("val_nrr", "Negative rejection"),
    ):
        ax[1].plot(hist["epoch"], hist[col], marker="o", label=label)
    ax[1].set_xlabel("Epoch")
    ax[1].set_title("Validation metrics")
    ax[1].legend()
    fig.tight_layout()
    fig.savefig(run_dir / "training_curves.png", dpi=130)
    plt.close(fig)

    cm_a = np.array(cm)
    fig, ax = plt.subplots(figsize=(11, 9))
    ax.imshow(cm_a, cmap="Blues")
    labels = [f"{i}:{ID2CLASS[i][:14]}" for i in range(15)]
    ax.set_xticks(range(15), labels, rotation=45, ha="right", fontsize=8)
    ax.set_yticks(range(15), labels, fontsize=8)
    for i in range(15):
        for j in range(15):
            ax.text(
                j,
                i,
                str(cm_a[i, j]),
                ha="center",
                va="center",
                fontsize=7,
                color="white" if cm_a[i, j] > cm_a.max() / 2 else "black",
            )
    ax.set_xlabel("Predicted")
    ax.set_ylabel("Target")
    ax.set_title("Confusion matrix (test)")
    fig.tight_layout()
    fig.savefig(run_dir / "confusion_matrix_test.png", dpi=130)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--work-dir", type=Path, default=Path("."))
    p.add_argument("--run-id", default=time.strftime("run_%Y%m%d_%H%M"))
    p.add_argument("--epochs", type=int)
    p.add_argument("--batch-size", type=int)
    p.add_argument("--samples-per-epoch", type=int)
    p.add_argument("--max-images", type=int)
    p.add_argument("--num-workers", type=int)
    args = p.parse_args()
    overrides = {
        k: v for k, v in vars(args).items() if k in TrainConfig.__dataclass_fields__ and v is not None
    }
    run(args.data_dir, args.work_dir, args.run_id, TrainConfig(**overrides))


if __name__ == "__main__":
    main()
