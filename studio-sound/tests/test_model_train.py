import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

from studio_sound.infer import restore
from studio_sound.models.bs_roformer import BSRoFormerCleaner, RoFormerConfig, bands_for
from studio_sound.sim import synth
from studio_sound.train.losses import RestorationLoss
from studio_sound.train.module import lr_at, param_groups

ROOT = Path(__file__).resolve().parents[1]


def tiny(**kw):
    base = dict(dim=32, depth=1, heads=2, dim_head=16, n_fft=512, hop_length=128, win_length=512)
    base.update(kw)
    return BSRoFormerCleaner(RoFormerConfig(**base))


@pytest.mark.parametrize("bins", [257, 513, 1025, 2049])
def test_band_layout_covers_all_bins(bins):
    b = bands_for(bins)
    assert sum(b) == bins and min(b) >= 1


def test_default_bands_match_lucidrains():
    assert len(bands_for(1025)) == 62


@pytest.mark.parametrize("channels", [1, 2])
def test_identity_at_init(channels):
    torch.manual_seed(0)
    m = tiny(audio_channels=channels).eval()
    x = torch.from_numpy(synth.instrument(np.random.default_rng(0), 1.0, 16000))[None]
    with torch.no_grad():
        y = m(x)
    assert y.shape == x.shape
    assert torch.max(torch.abs(y - x)) < 1e-4


def test_lucidrains_parameter_names():
    names = set(tiny().state_dict())
    for k in ["band_split.to_features.0.0.gamma", "band_split.to_features.0.1.weight",
              "layers.0.0.layers.0.0.to_qkv.weight", "layers.0.0.layers.0.0.to_gates.weight",
              "layers.0.1.layers.0.1.net.1.weight", "layers.0.1.layers.0.1.net.4.weight", "final_norm.gamma"]:
        assert k in names, k


def test_grad_checkpointing_matches():
    torch.manual_seed(0)
    a = tiny()
    for p in a.head.parameters():  # leave identity so outputs depend on the backbone
        torch.nn.init.normal_(p, std=0.01)
    b = tiny(grad_checkpointing=True)
    b.load_state_dict(a.state_dict())
    x = torch.randn(2, 8000)
    ya, yb = a.train()(x), b.train()(x)
    assert torch.allclose(ya, yb, atol=1e-5)
    ya.pow(2).mean().backward()
    yb.pow(2).mean().backward()
    ga = a.band_split.to_features[0][1].weight.grad
    gb = b.band_split.to_features[0][1].weight.grad
    assert torch.allclose(ga, gb, atol=1e-5)


def test_overfits_one_batch():
    torch.manual_seed(0)
    rng = np.random.default_rng(0)
    clean = torch.from_numpy(np.stack([synth.instrument(rng, 0.5, 16000) for _ in range(2)]))
    noisy = clean + 0.05 * torch.randn_like(clean)
    m = tiny()
    opt = torch.optim.Adam(m.parameters(), 2e-3)
    loss_fn = RestorationLoss()
    first = None
    for _ in range(40):
        loss, parts = loss_fn(m(noisy), clean)
        opt.zero_grad()
        loss.backward()
        opt.step()
        first = first or (loss.item(), parts["l1"])
    assert loss.item() < 0.9 * first[0] and parts["l1"] < 0.6 * first[1]


def test_param_groups_freeze_and_lr_mult():
    m = tiny()
    groups = param_groups(m, {"lr": 1e-3, "freeze": ["band_split"], "lr_mult": {"layers": 0.1}})
    assert not any(p.requires_grad for p in m.band_split.parameters())
    lrs = sorted(g["lr"] for g in groups)
    assert lrs == pytest.approx([1e-4, 1e-3])


def test_lr_schedule():
    tc = {"steps": 100, "warmup_steps": 10, "min_lr_ratio": 0.1}
    assert lr_at(0, tc) == pytest.approx(0.1) and lr_at(9, tc) == pytest.approx(1.0)
    assert lr_at(100, tc) == pytest.approx(0.1)


def test_overlap_add_is_seamless():
    class Identity(torch.nn.Module):
        def forward(self, x):
            return x
    x = synth.instrument(np.random.default_rng(1), 7.3, 16000)
    y = restore(Identity(), x, 16000, chunk_s=2.0, overlap=0.25, device="cpu")
    assert np.max(np.abs(y - x)) < 1e-6


def test_param_groups_unfreeze_on_second_call():
    m = tiny()
    param_groups(m, {"lr": 1e-3, "freeze": ["band_split"]})
    param_groups(m, {"lr": 1e-3})
    assert all(p.requires_grad for p in m.parameters())


def test_train_smoke_and_resume(tmp_path):
    out = tmp_path / "run"
    cmd = [sys.executable, "-m", "studio_sound.train.train", "configs/experiments/smoke.yaml", f"paths.outputs={out}",
           "--synthetic"]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    run = Path(str(out) + "_synthetic")
    assert (run / "ckpt_last.ckpt").exists() and (run / "ckpt_best.ckpt").exists()
    assert (run / "logs" / "version_0" / "metrics.csv").exists()
    res = json.loads((run / "result.json").read_text())
    assert res["steps"] == 5 and "fwssnr" in res["val_final"] and "fwssnr" in res["val_input_baseline"]
    r2 = subprocess.run(cmd + ["train.steps=7"], cwd=ROOT, capture_output=True, text=True)
    assert r2.returncode == 0, r2.stderr[-2000:]
    assert "resumed" in r2.stdout and '"steps": 7' in r2.stdout
    assert (run / "logs" / "version_1" / "metrics.csv").exists()  # first run's log kept


def test_resume_continues_with_new_examples(tmp_path, monkeypatch):
    """A resumed run draws the next simulator examples, not the first ones again."""
    from studio_sound.config import load_config
    from studio_sound.train import data as data_mod
    from studio_sound.train.train import train
    seen = []
    orig = data_mod.SimulatedPairs.__getitem__

    def spy(self, i):
        if self.split == "train":
            seen.append(int(i))
        return orig(self, i)

    monkeypatch.setattr(data_mod.SimulatedPairs, "__getitem__", spy)
    cfg = load_config(ROOT / "configs/experiments/smoke.yaml", [f"paths.outputs={tmp_path / 'r'}", "train.steps=3",
                                                                "train.val_n=0", "train.ckpt_every=3"])
    assert train(cfg, synthetic=True)["steps"] == 3
    assert seen == list(range(6))  # batch 2 × 3 steps
    seen.clear()
    cfg["train"]["steps"] = 5
    assert train(cfg, synthetic=True)["steps"] == 5
    assert seen == list(range(6, 10))


def test_checkpoint_reload_and_predict(tmp_path):
    """Lightning checkpoint → load_cleaner → Trainer.predict writes restored files."""
    import soundfile as sf
    from studio_sound.config import load_config
    from studio_sound.infer import load_cleaner, main as infer_main
    from studio_sound.train.train import train
    cfg = load_config(ROOT / "configs/experiments/smoke.yaml", [f"paths.outputs={tmp_path / 'r'}", "train.steps=2",
                                                                "train.val_n=0"])
    train(cfg, synthetic=True)
    module, cfg2 = load_cleaner(tmp_path / "r" / "ckpt_last.ckpt")
    assert cfg2["train"]["steps"] == 2
    trained = torch.load(tmp_path / "r" / "ckpt_last.ckpt", weights_only=False)["state_dict"]
    for k, v in module.state_dict().items():
        assert torch.equal(v, trained[k]), k
    sr = cfg["audio"]["sample_rate"]
    (tmp_path / "in").mkdir()
    x = synth.instrument(np.random.default_rng(3), 2.5, sr)
    sf.write(tmp_path / "in" / "a_degraded.wav", x, sr, subtype="FLOAT")
    assert infer_main(["--ckpt", str(tmp_path / "r" / "ckpt_last.ckpt"), "--in", str(tmp_path / "in"),
                       "--out", str(tmp_path / "out"), "--chunk", "1.0"]) == 0
    y, ysr = sf.read(tmp_path / "out" / "a_pred.wav")
    assert ysr == sr and len(y) == len(x)
    with torch.no_grad():
        ref = restore(module.model, x.astype(np.float32), sr, 1.0, 0.25, "cpu")
    assert np.max(np.abs(y - ref)) < 1e-4  # 24-bit file


def test_init_from_previous_phase(tmp_path):
    """train.init_from loads the previous phase's weights (model only)."""
    from studio_sound.config import load_config
    from studio_sound.train.module import CleanerModule
    from studio_sound.train.train import train
    cfg = load_config(ROOT / "configs/experiments/smoke.yaml", [f"paths.outputs={tmp_path / 'a'}", "train.steps=2",
                                                                "train.val_n=0"])
    train(cfg, synthetic=True)
    cfg_b = load_config(ROOT / "configs/experiments/smoke.yaml",
                        [f"paths.outputs={tmp_path / 'b'}", f"train.init_from={tmp_path / 'a' / 'ckpt_last.ckpt'}"])
    b = CleanerModule(cfg_b)
    a = torch.load(tmp_path / "a" / "ckpt_last.ckpt", weights_only=False)["state_dict"]
    for k, v in b.state_dict().items():
        assert torch.equal(v, a[k]), k
