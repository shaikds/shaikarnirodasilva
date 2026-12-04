"""LightningModule for the cleaner: loss, optimiser + LR schedule, validation metrics, prediction.

The network itself stays a plain ``nn.Module`` (``studio_sound.models.bs_roformer``) so it can
be exported or used without Lightning; this module wraps it as ``self.model``.

Checkpoints store the resolved config and the exact architecture (``model_params``), so
``CleanerModule.load_from_checkpoint(path)`` rebuilds the model without the pretrained file.
"""

from __future__ import annotations

import math

import lightning as L
import numpy as np
import torch
from torch import nn

from studio_sound.eval.metrics import fwssnr, lsd, multi_mel_snr
from studio_sound.models.bs_roformer import BSRoFormerCleaner, RoFormerConfig, build_model, config_dict
from studio_sound.train.losses import RestorationLoss

VAL_METRICS = {"fwssnr": (fwssnr, "max"), "multi_mel_snr": (multi_mel_snr, "max"), "lsd": (lsd, "min")}


def param_groups(model: nn.Module, tc: dict) -> list[dict]:
    """Freeze ``train.freeze`` prefixes; ``train.lr_mult`` {prefix: multiplier} for the rest.

    Sets ``requires_grad`` on every parameter, so calling it again with other settings
    (e.g. the GPU pilot switching between phase A and phase C) undoes an earlier freeze."""
    freeze = tuple(tc.get("freeze", []) or [])
    mults = sorted((tc.get("lr_mult", {}) or {}).items(), key=lambda kv: -len(kv[0]))
    groups: dict[float, list] = {}
    for name, p in model.named_parameters():
        frozen = bool(freeze) and name.startswith(freeze)
        p.requires_grad_(not frozen)
        if frozen:
            continue
        m = next((v for k, v in mults if name.startswith(k)), 1.0)
        groups.setdefault(float(m), []).append(p)
    return [{"params": ps, "lr": tc["lr"] * m, "lr_mult": m} for m, ps in groups.items()]


def lr_at(step: int, tc: dict) -> float:
    """Linear warmup, then cosine down to min_lr_ratio · lr. Returns a factor."""
    warm, total = tc.get("warmup_steps", 0), tc["steps"]
    if step < warm:
        return (step + 1) / warm
    prog = min(1.0, (step - warm) / max(1, total - warm))
    floor = tc.get("min_lr_ratio", 0.05)
    return floor + (1 - floor) * 0.5 * (1 + math.cos(math.pi * prog))


def build_network(cfg: dict) -> tuple[BSRoFormerCleaner, dict]:
    """Network for a fresh run: from ``model.pretrained`` (architecture read off the
    checkpoint) or from ``model.params``; then ``train.init_from`` weights if set."""
    if cfg["model"].get("pretrained"):
        from studio_sound.models.pretrained import build_for_config
        model, report = build_for_config(cfg["model"])
    else:
        model, report = build_model(cfg["model"], cfg["stft"]), {}
    init_from = cfg["train"].get("init_from")
    if init_from:  # previous fine-tuning phase: model weights only (fresh optimiser and schedule)
        sd = torch.load(init_from, map_location="cpu", weights_only=False)["state_dict"]
        model.load_state_dict({k[len("model."):]: v for k, v in sd.items() if k.startswith("model.")})
        report["init_from"] = str(init_from)
    return model, report


class CleanerModule(L.LightningModule):
    def __init__(self, cfg: dict, model_params: dict | None = None, model: nn.Module | None = None):
        super().__init__()
        self.load_report: dict = {}
        if model is not None:                      # prebuilt (GPU pilot)
            self.model = model
        elif model_params is not None:             # load_from_checkpoint: exact saved architecture
            self.model = BSRoFormerCleaner(RoFormerConfig.from_dict(model_params))
        else:                                      # fresh run
            self.model, self.load_report = build_network(cfg)
        self.model.cfg.grad_checkpointing = bool(cfg["train"].get("grad_checkpointing", False))
        self.save_hyperparameters({"cfg": cfg, "model_params": config_dict(self.model.cfg)})
        self.cfg = cfg
        self.loss_fn = RestorationLoss(**cfg["train"].get("loss", {}))
        self.sr = cfg["audio"]["sample_rate"]
        self.input_baseline: dict | None = None    # metrics of the degraded input, first validation
        self._baseline_acc: dict | None = None
        self.last_val: tuple[int, dict] | None = None

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.model(x)

    # ------------------------------------------------------------ training
    def training_step(self, batch, batch_idx):
        deg, tgt = batch
        pred = self(deg)
        with torch.autocast(self.device.type, enabled=False):  # STFT losses in fp32
            loss, parts = self.loss_fn(pred.float(), tgt.float())
        self.log("train/loss", loss, prog_bar=True)
        self.log_dict({f"train/{k}": v for k, v in parts.items()})
        self.log("train/lr", self.trainer.optimizers[0].param_groups[0]["lr"])
        return loss

    def on_before_optimizer_step(self, optimizer):
        if self.global_step % max(1, self.trainer.log_every_n_steps) == 0:
            norms = [p.grad.detach().float().norm() for p in self.model.parameters() if p.grad is not None]
            if norms:
                self.log("train/grad_norm", torch.linalg.vector_norm(torch.stack(norms)))

    def configure_optimizers(self):
        tc = self.cfg["train"]
        opt = torch.optim.AdamW(param_groups(self.model, tc), lr=tc["lr"], betas=(0.9, 0.99),
                                weight_decay=tc.get("weight_decay", 0.0))
        sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: lr_at(s, tc))
        return {"optimizer": opt, "lr_scheduler": {"scheduler": sched, "interval": "step"}}

    # ------------------------------------------------------------ validation
    def validation_step(self, batch, batch_idx):
        deg, tgt = batch
        pred = self(deg).float().cpu().numpy()
        deg_np, tgt_np = deg.float().cpu().numpy(), tgt.float().cpu().numpy()
        n = len(pred)
        for name, (fn, _) in VAL_METRICS.items():
            v = float(np.mean([fn(p, r, self.sr) for p, r in zip(pred, tgt_np)]))
            self.log(f"val/{name}", v, batch_size=n, sync_dist=True)
        if self.input_baseline is None and not self.trainer.sanity_checking:
            acc = self._baseline_acc = self._baseline_acc or {k: [] for k in VAL_METRICS}
            for name, (fn, _) in VAL_METRICS.items():
                acc[name] += [fn(d, r, self.sr) for d, r in zip(deg_np, tgt_np)]

    def on_validation_epoch_end(self):
        if self.trainer.sanity_checking:
            return
        if self.input_baseline is None and self._baseline_acc:
            self.input_baseline = {k: round(float(np.mean(v)), 4) for k, v in self._baseline_acc.items()}
            self._baseline_acc = None
        metrics = {k.split("/", 1)[1]: round(float(v), 4) for k, v in self.trainer.callback_metrics.items()
                   if k.startswith("val/")}
        self.last_val = (self.global_step, metrics)

    # ------------------------------------------------------------ prediction (studio_sound.infer)
    def predict_step(self, batch, batch_idx):
        from studio_sound.infer import restore
        pc = getattr(self, "predict_cfg", {})
        y = restore(self.model, batch["audio"], self.sr, pc.get("chunk_s", self.cfg["audio"]["segment_seconds"]),
                    pc.get("overlap", 0.25), self.device, pc.get("batch", 4))
        return {"path": batch["path"], "audio": y}
