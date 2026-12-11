import copy
from pathlib import Path

import numpy as np
import pytest

from studio_sound.config import load_config
from studio_sound.sim import dsp, synth
from studio_sound.sim.pools import PraRirPool, SyntheticPool, build_pools
from studio_sound.sim.simulator import DamageSimulator

ROOT = Path(__file__).resolve().parents[1]
SR = 44100


@pytest.fixture(scope="module")
def cfg():
    c = load_config(ROOT / "configs/experiments/smoke.yaml")
    c["audio"]["segment_seconds"] = 2.0
    return c


def make(cfg, seed=0, **stage_overrides):
    c = copy.deepcopy(cfg)
    for path, value in stage_overrides.items():
        node = c["sim"]
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    return DamageSimulator(c, build_pools(c, Path("."), "train", synthetic=True), seed=seed)


def only(cfg, *stages, **kw):
    """Simulator with only the given stages on, each at prob 1."""
    over = {}
    for s in ("room", "noise", "mic", "phone"):
        over[f"{s}__enabled"] = s in stages
        over[f"{s}__prob"] = 1.0
    over.update(kw)
    return make(cfg, **over)


def lag(a, b):
    return dsp.xcorr_lag(a, b, max_lag=2000)


def test_length_no_nan_all_stages(cfg):
    sim = only(cfg, "room", "noise", "mic", "phone")
    for i in range(8):
        out = sim.sample(i)
        n = int(2.0 * SR)
        assert out["degraded"].shape == (n,) and out["target"].shape == (n,)
        assert np.isfinite(out["degraded"]).all() and np.isfinite(out["target"]).all()
        assert np.max(np.abs(out["degraded"])) <= 1.0 and np.max(np.abs(out["target"])) <= 1.0


def test_deterministic(cfg):
    a, b = make(cfg, seed=3).sample(5), make(cfg, seed=3).sample(5)
    assert np.array_equal(a["degraded"], b["degraded"]) and a["params"] == b["params"]
    assert not np.array_equal(a["degraded"], make(cfg, seed=4).sample(5)["degraded"])


def test_no_clipping_before_clipping_stage(cfg):
    sim = only(cfg, "room", "noise", "mic", "phone", phone__clipping__prob=0.0, phone__codec__prob=0.0,
               phone__noise_suppression__prob=0.0, phone__resample__prob=0.0)
    for i in range(6):
        out = sim.sample(i)
        x = np.abs(out["degraded"])
        assert np.sum(x >= 0.999 * x.max()) <= 3, "flat-topped peak: something clipped"
    # without the phone stage the headroom guard keeps everything below full scale
    for i in range(6):
        assert only(cfg, "room", "noise", "mic").sample(i)["pre_clip_peak"] <= 0.99 + 1e-6


def test_clipping_stage_clips(cfg):
    sim = only(cfg, "phone", phone__agc__prob=0.0, phone__compressor__prob=0.0, phone__clipping__prob=1.0,
               phone__clipping__drive_db=[12.0, 12.0], phone__clipping__soft_prob=0.0,
               phone__noise_suppression__prob=0.0, phone__resample__prob=0.0, phone__codec__prob=0.0)
    out = sim.sample(0)
    assert float(out["params"]["phone_clip_fraction"]) > 0.01


class _FixedPool:
    name = "fixed"

    def __init__(self, h):
        self.h = h

    def __len__(self):
        return 1

    def item(self, rng, seconds=None):
        return self.h.copy(), {"file": "fixed"}


@pytest.mark.parametrize("seed", range(3))
def test_target_aligned_after_direct_path_shift(cfg, seed):
    """degraded must equal target convolved with the RIR re-timed so its direct path is at t=0.

    (A plain cross-correlation can't test this: in a reverberant room it peaks on reflections.)
    """
    import pyroomacoustics as pra
    h, meta = PraRirPool(SR, rt60=(0.3, 0.6), distance=(0.5, 3.0)).item(np.random.default_rng(seed))
    dist = float(dict(kv.split("=") for kv in meta["label"].split(","))["d"])
    theory = dist / pra.constants.get("c") * SR + pra.constants.get("frac_delay_length") // 2
    sim = only(cfg, "room", output__target_level="tracked")
    sim.pools["rir"] = _FixedPool(h)
    out = sim.sample(seed)
    d = out["params"]["room_direct_delay"]
    assert abs(d - theory) <= 1
    hn = (h / h[d]).astype(np.float64)
    n = len(out["target"])

    def rebuild(t):  # degraded[n] = sum_k h[k] * target[n + d - k]
        return np.convolve(t, hn)[d: d + n]

    start, stop = len(hn), n - d  # skip both edges, where the excerpt lacks outside history
    deg = out["degraded"][start:stop]
    err = dsp.rms(rebuild(out["target"])[start:stop] - deg) / dsp.rms(deg)
    assert err < 1e-3, err
    # a one-sample misalignment is clearly worse
    wrong = dsp.rms(rebuild(np.roll(out["target"], 1))[start:stop] - deg) / dsp.rms(deg)
    assert wrong > 10 * err


def test_simple_rir_aligned_by_xcorr(cfg):
    sim = only(cfg, "room")  # synthetic RIRs: strong direct path, so xcorr peaks at lag 0
    for i in range(4):
        out = sim.sample(i)
        assert abs(lag(out["target"], out["degraded"])) <= 1


def test_alignment_survives_mic_and_phone(cfg):
    sim = only(cfg, "room", "mic", "phone", room__prob=1.0, phone__noise_suppression__prob=0.0)
    for i in range(4):
        out = sim.sample(i)
        assert abs(lag(out["target"], out["degraded"])) <= 2, out["params"]


def test_all_stages_off_is_identity_up_to_gain(cfg):
    out = only(cfg).sample(1)
    c = np.corrcoef(out["degraded"], out["target"])[0, 1]
    assert c > 0.9999


def test_noise_snr_is_what_was_asked(cfg):
    sim = only(cfg, "noise", noise__snr_db=[10.0, 10.0], noise__second_noise_prob=0.0, output__target_level="tracked")
    out = sim.sample(2)
    noise = out["degraded"] - out["target"]
    snr = 20 * np.log10(dsp.active_rms(out["target"], SR) / dsp.rms(noise))
    assert abs(snr - 10.0) < 0.5


def test_switching_a_stage_off_removes_its_params(cfg):
    p = only(cfg, "noise").sample(0)["params"]
    assert "noise_snr_db" in p and "room_direct_delay" not in p and not any(k.startswith("mic_") for k in p)


@pytest.mark.parametrize("codec,kbps", [("aac", 64), ("opus", 24)])
def test_codec_roundtrip_is_aligned(codec, kbps):
    x = synth.instrument(np.random.default_rng(0), 2.0, SR)
    y = dsp.codec_roundtrip(x, SR, codec, kbps)
    assert y.shape == x.shape and abs(lag(x, y)) <= 1
    assert np.corrcoef(x, y)[0, 1] > 0.9


def test_direct_path_index():
    h = synth.exp_rir(np.random.default_rng(1), SR, pre_delay_s=0.01, drr_db=-3)
    assert dsp.direct_path_index(h, sr=SR) == int(0.01 * SR)


def test_export_review_script(tmp_path):
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "scripts/export_sim_review.py", "configs/experiments/sim_review.yaml",
                        "audio.segment_seconds=2.0", "--synthetic", "--n", "3", "--out", str(tmp_path)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    import csv
    import soundfile as sf
    rows = list(csv.DictReader(open(tmp_path / "params.csv")))
    assert len(rows) == 3 and "source_level_dbfs" in rows[0]
    info = sf.info(str(tmp_path / "000_degraded.wav"))
    assert info.samplerate == SR and info.channels == 1


def test_kit_entry_sums_files_and_fixes_polarity(tmp_path):
    import numpy as np
    import soundfile as sf
    from studio_sound.sim.pools import Entry, load_entry
    sr = 16000
    t = np.arange(sr) / sr
    top = (0.3 * np.sin(2 * np.pi * 200 * t)).astype("float32")
    sf.write(tmp_path / "top.wav", top, sr)
    sf.write(tmp_path / "bottom.wav", -top, sr)                     # same snare, opposite polarity
    sf.write(tmp_path / "kick.wav", (0.2 * np.sin(2 * np.pi * 60 * t)).astype("float32"), sr)
    e = Entry(tmp_path / "top.wav", 1.0, sr, "rawstems", "Rhy/DK/KIT", (tmp_path / "bottom.wav", tmp_path / "kick.wav"))
    x = load_entry(e, sr)
    assert np.abs(x).max() > 0.55            # top + flipped bottom add up (0.6 + kick), they do not cancel
    part = load_entry(e, sr, 0.25, 0.5)
    assert len(part) == sr // 2
    single = load_entry(Entry(tmp_path / "top.wav", 1.0, sr), sr)
    assert np.allclose(single, top, atol=1e-4)


def test_balanced_source_pool_gives_each_family_its_share():
    import numpy as np
    from pathlib import Path
    from studio_sound.sim.pools import Entry, ManifestPool, instrument_group
    es = ([Entry(Path(f"g{i}.wav"), 100.0, 16000, "rawstems", "Gtr/EG/x") for i in range(40)]
          + [Entry(Path("k.wav"), 100.0, 16000, "rawstems", "Rhy/DK/KIT")]
          + [Entry(Path("a.wav"), 50.0, 16000, "rawstems", "Gtr/AG/y")])
    assert [instrument_group(e) for e in es[-2:]] == ["drums", "guitar_acoustic"]
    plain = ManifestPool("source", es, 16000)
    bal = ManifestPool("source", es, 16000, {"by": "instrument", "weights": {"guitar_electric": 1, "drums": 1}})
    assert bal.group_share["guitar_electric"] == pytest.approx(1 / 3, abs=1e-3)
    assert bal.group_share["drums"] == pytest.approx(1 / 3, abs=1e-3)
    assert plain.p[:40].sum() > 0.9        # by hours the electric guitars dominate
    zero = ManifestPool("source", es, 16000, {"by": "instrument", "weights": {"drums": 0}})
    assert zero.group_share["drums"] == 0


def test_short_noise_event_is_not_looped():
    import numpy as np
    from studio_sound.sim.simulator import DamageSimulator
    cfg = load_config(ROOT / "configs/experiments/sim_review.yaml", ["audio.segment_seconds=10.0"])
    sim = DamageSimulator(cfg, build_pools(cfg, None, "val", synthetic=True), seed=0)
    class Tap:                         # a 0.3 s click
        def item(self, rng, seconds=None):
            z = np.zeros(int(0.3 * 44100), np.float32); z[:2000] = 1.0
            return z, {"file": "tap.wav"}
    sim.pools["noise"] = Tap()
    st = type("S", (), {})()
    st.n, st.sr, st.params = 10 * 44100, 44100, {}
    st.x = (0.1 * np.sin(2 * np.pi * 220 * np.arange(st.n) / 44100)).astype(np.float32)
    clean = st.x.copy()
    sim.noise(np.random.default_rng(1), st)
    added = st.x - clean
    on = np.abs(added) > 1e-6
    assert 0 < on.mean() < 0.15            # a few short events, silence in between (a loop would fill >15%)
