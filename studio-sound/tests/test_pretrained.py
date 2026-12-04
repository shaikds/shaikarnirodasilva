"""Backbone loading from a lucidrains/ZFTurbo-style separator checkpoint (fake, built locally)."""

import numpy as np
import pytest
import torch
import yaml

from studio_sound.models.bs_roformer import BSRoFormerCleaner, RoFormerConfig
from studio_sound.models.pretrained import build_from_checkpoint, infer_config, load_backbone
from studio_sound.sim import synth

ARCH = dict(dim=32, depth=2, heads=2, dim_head=16, n_fft=512, hop_length=128, win_length=512, audio_channels=2)


def fake_separator(tmp_path, gated=True):
    torch.manual_seed(0)
    src = BSRoFormerCleaner(RoFormerConfig(**ARCH, gated_attention=gated, band_energy=False))
    for p in src.parameters():
        torch.nn.init.normal_(p, std=0.02)
    sd = {f"model.{k}": v for k, v in src.state_dict().items() if not k.startswith("head.")}
    sd["model.mask_estimators.0.to_freqs.0.0.weight"] = torch.zeros(4, 32)  # separator heads: dropped
    sd["model.layers.0.0.layers.0.0.rotary_embed.freqs"] = torch.zeros(8)    # buffer we don't keep
    path = tmp_path / "sw.ckpt"
    torch.save({"state_dict": sd, "epoch": 3}, path)
    (tmp_path / "config_sw.yaml").write_text(yaml.safe_dump(
        {"model": {"dim": 32, "stft_n_fft": 512, "stft_hop_length": 128, "stft_win_length": 512}}))
    return src, path


def test_infer_config_and_load(tmp_path):
    src, path = fake_separator(tmp_path)
    model, rep = build_from_checkpoint(path)
    a = rep["arch"]
    assert (a["dim"], a["depth"], a["heads"], a["dim_head"], a["audio_channels"]) == (32, 2, 2, 16, 2)
    assert sum(a["freqs_per_bands"]) == 257 and rep["stft"]["hop_length"] == 128
    assert "mask_estimators" in rep["skipped_top_level"]
    for k, v in src.state_dict().items():
        if k.startswith(("band_split.", "layers.", "final_norm.")):
            assert torch.equal(model.state_dict()[k], v), k


def test_loaded_model_starts_as_identity(tmp_path):
    _, path = fake_separator(tmp_path)
    model, _ = build_from_checkpoint(path, band_energy=True)
    x = torch.from_numpy(synth.instrument(np.random.default_rng(1), 1.0, 16000))[None]
    with torch.no_grad():
        y = model.eval()(x)
    assert torch.max(torch.abs(y - x)) < 1e-4


def test_ungated_heads_guess_flagged(tmp_path):
    _, path = fake_separator(tmp_path, gated=False)
    _, rep = build_from_checkpoint(path)
    assert rep["arch"]["_heads_guessed"] and not rep["arch"]["gated_attention"]


def test_mismatch_is_loud(tmp_path):
    _, path = fake_separator(tmp_path)
    wrong = BSRoFormerCleaner(RoFormerConfig(**{**ARCH, "dim": 64}))
    with pytest.raises(ValueError, match="backbone mismatch"):
        load_backbone(wrong, path)


def test_not_a_roformer():
    with pytest.raises(ValueError):
        infer_config({"foo.weight": torch.zeros(2)})


def test_gpu_pilot_dry_run(tmp_path):
    import json
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    md = tmp_path / "pilot.md"
    r = subprocess.run([sys.executable, "scripts/gpu_pilot.py", "configs/experiments/gpu_pilot.yaml", "--dry-run",
                        "--md", str(md), f"paths.outputs={tmp_path / 'out'}", "pilot.e2e_minutes=0.02",
                        "pilot.sim_seconds=1"], cwd=root, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr[-2000:]
    pilot = json.loads((tmp_path / "out_dryrun" / "pilot.json").read_text())
    assert pilot["best"] and pilot["sim"]["n"] > 0 and pilot["e2e"]["steps"] >= 1
    est = pilot["estimate"]
    assert est["total_gpu_days"] > 0 and set(est["phases"]) == {"A", "B", "C"}
    assert "DRY RUN" in md.read_text()


def test_train_with_pretrained_backbone(tmp_path):
    """train.py builds the model from the checkpoint when model.pretrained is set, and the
    Lightning checkpoint reloads later without the pretrained file."""
    from pathlib import Path
    from studio_sound.config import load_config
    from studio_sound.infer import load_cleaner
    from studio_sound.train.train import train
    _, ckpt = fake_separator(tmp_path)
    root = Path(__file__).resolve().parents[1]
    cfg = load_config(root / "configs/experiments/smoke.yaml",
                      [f"model.pretrained={ckpt}", f"paths.outputs={tmp_path / 'run'}", "train.steps=2",
                       "audio.sample_rate=16000", "train.val_n=1"])
    res = train(cfg, synthetic=True, resume=False)
    assert res["steps"] == 2 and "val_final" in res
    ckpt.unlink()  # the separator checkpoint is gone; the trained one must not need it
    module, _ = load_cleaner(tmp_path / "run" / "ckpt_last.ckpt")
    assert module.model.cfg.audio_channels == 2 and module.model.cfg.dim == 32


def test_pilot_sweep_handles_oom(monkeypatch):
    """Out-of-memory inside Lightning's fit ends the batch doubling and tries the midpoint."""
    import importlib.util
    from pathlib import Path
    from studio_sound.config import load_config
    from studio_sound.models.bs_roformer import BSRoFormerCleaner, RoFormerConfig
    from studio_sound.train.module import CleanerModule
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("gpu_pilot", root / "scripts" / "gpu_pilot.py")
    pilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)
    orig = CleanerModule.training_step

    def fake_oom(self, batch, batch_idx):
        if batch[0].shape[0] >= 3:
            raise torch.OutOfMemoryError("CUDA out of memory (simulated)")
        return orig(self, batch, batch_idx)

    monkeypatch.setattr(CleanerModule, "training_step", fake_oom)
    cfg = load_config(root / "configs/experiments/gpu_pilot.yaml")
    pilot.deep_update(cfg, pilot.DRY_RUN)
    cfg["pilot"].update(segments_s=[0.25], max_batch=8, probe_steps=1, modes=["full"])
    model = BSRoFormerCleaner(RoFormerConfig(**ARCH))
    rows = pilot.sweep(model, cfg, log=lambda r: None)
    assert [(r["batch"], r["ok"]) for r in rows] == [(1, True), (2, True), (4, False), (3, False)]
    assert pilot.best_per_segment(rows)[("full", 0.25)]["batch"] == 2
