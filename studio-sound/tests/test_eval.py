import copy
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from studio_sound.config import load_config
from studio_sound.eval import metrics as M
from studio_sound.eval.calibrate import alter
from studio_sound.eval.notecheck import compare, load_thresholds
from studio_sound.eval.run import clip_key, evaluate
from studio_sound.sim import synth
from studio_sound.sim.pools import build_pools
from studio_sound.sim.simulator import DamageSimulator

ROOT = Path(__file__).resolve().parents[1]
SR = 44100


@pytest.fixture(scope="module")
def pairs(tmp_path_factory):
    """6 synthetic (degraded, clean) pairs written to clean/ and degraded/."""
    cfg = load_config(ROOT / "configs/experiments/sim_review.yaml", ["audio.segment_seconds=4.0"])
    sim = DamageSimulator(cfg, build_pools(cfg, Path("."), "val", synthetic=True), seed=1)
    d = tmp_path_factory.mktemp("pairs")
    (d / "clean").mkdir()
    (d / "degraded").mkdir()
    for i in range(6):
        ex = sim.sample(i)
        sf.write(d / "clean" / f"{i:03d}_target.wav", ex["target"], SR)
        sf.write(d / "degraded" / f"{i:03d}_degraded.wav", ex["degraded"], SR)
    return d


def test_identical_inputs_give_perfect_scores():
    x = synth.instrument(np.random.default_rng(0), 3.0, SR)
    assert M.multi_mel_snr(x, x, SR) == M.SNR_CAP
    assert M.si_sdr(x, x) == M.SNR_CAP
    assert M.fwssnr(x, x, SR) == pytest.approx(35.0)
    assert M.lsd(x, x) == pytest.approx(0.0, abs=1e-9)
    assert M.mrs(x, x) == pytest.approx(0.0, abs=1e-9)
    assert M.l1_sd(x, x) == pytest.approx(0.0, abs=1e-9)


def test_metrics_get_worse_with_more_noise():
    rng = np.random.default_rng(0)
    x = synth.instrument(rng, 3.0, SR)
    n = synth.colored_noise(rng, len(x), -3)
    scores = []
    for snr in (30, 10, 0):
        y = x + n * (np.std(x) / np.std(n)) * 10 ** (-snr / 20)
        scores.append({k: f(y, x, SR) for k, (f, _) in M.REFERENCE_METRICS.items()})
    for k, (_, better) in M.REFERENCE_METRICS.items():
        vals = [s[k] for s in scores]
        assert vals == sorted(vals, reverse=(better == "higher")), (k, vals)


def test_clip_key_matching():
    assert clip_key(Path("000_degraded.wav")) == clip_key(Path("000_target.wav")) == "000"
    assert clip_key(Path("song-a_pred.flac")) == "song-a"


def test_harness_clean_vs_clean_is_perfect_with_no_flags(pairs, tmp_path):
    s = evaluate(pairs / "clean", pairs / "clean", out_dir=tmp_path, quiet=True)
    assert s["n_clips"] == 6 and s["note_flagged"] == 0
    assert s["mean_multi_mel_snr"] == M.SNR_CAP and s["mean_lsd"] == 0.0
    assert s["mean_fwssnr"] == pytest.approx(35.0)
    assert json.loads((tmp_path / "summary.json").read_text())["n_clips"] == 6


def test_harness_degraded_vs_clean_is_clearly_worse(pairs, tmp_path):
    s = evaluate(pairs / "degraded", pairs / "clean", out_dir=tmp_path, quiet=True)
    assert s["mean_multi_mel_snr"] < 30 and s["mean_fwssnr"] < 25 and s["mean_lsd"] > 1.0


def test_harness_without_reference(pairs, tmp_path):
    s = evaluate(pairs / "clean", None, input_dir=pairs / "degraded", out_dir=tmp_path, quiet=True)
    assert "mean_fwssnr" not in s and "note_flagged" in s


DEFAULTS = load_thresholds(Path("/nonexistent/note_check.yaml"))  # built-in values: tests must not move when recalibrated


def _drums(rng, seconds, sr):
    """Unpitched hits (decaying noise bursts, two timbres) on an uneven grid."""
    x = np.zeros(int(seconds * sr), np.float32)
    for t in np.arange(0.2, seconds - 0.4, 0.3) + rng.uniform(-0.02, 0.02, int((seconds - 0.6) / 0.3) + 1)[:len(np.arange(0.2, seconds - 0.4, 0.3))]:
        n = int(0.15 * sr)
        env = np.exp(-np.arange(n) / (0.03 * sr))
        hit = env * rng.standard_normal(n) * (1.0 if rng.random() < 0.5 else 0.5)
        i = int(t * sr)
        x[i:i + n] += hit[: len(x) - i].astype(np.float32)
    return 0.3 * x / (np.abs(x).max() + 1e-9)


def test_note_checker_flags_changed_notes():
    thr = DEFAULTS
    rng = np.random.default_rng(3)
    x = synth.instrument(rng, 8.0, SR)
    assert not compare(x, x, SR).flags(thr)
    for kind in ("pitch", "move", "shift"):
        assert compare(x, alter(x, SR, kind, np.random.default_rng(1)), SR).flags(thr), kind


def test_note_checker_flags_timing_and_names_the_cause():
    thr = DEFAULTS
    x = synth.instrument(np.random.default_rng(3), 8.0, SR)
    late = np.concatenate([np.zeros(int(0.04 * SR), np.float32), x[: -int(0.04 * SR)]])
    assert "timing" in compare(x, late, SR).flags(thr)


def test_note_checker_flags_deleted_note():
    thr = DEFAULTS
    x = synth.instrument(np.random.default_rng(5), 8.0, SR)
    hits = sum(bool(compare(x, alter(x, SR, "delete", np.random.default_rng(i)), SR).flags(thr)) for i in range(6))
    assert hits >= 4, hits  # most deletions are caught (quiet ones can slip through, see docstring)


def test_note_checker_works_on_drums():
    thr = DEFAULTS
    rng = np.random.default_rng(7)
    x = _drums(rng, 8.0, SR)
    assert not compare(x, x, SR).flags(thr)
    assert not compare(x + 0.003 * rng.standard_normal(len(x)).astype(np.float32), x, SR).flags(thr)  # noise only
    assert compare(x, alter(x, SR, "shift", np.random.default_rng(1)), SR).flags(thr)
    assert compare(x, alter(x, SR, "move", np.random.default_rng(1)), SR).flags(thr)


def test_note_checker_tolerates_noise_and_filtering():
    thr = DEFAULTS
    rng = np.random.default_rng(4)
    x = synth.instrument(rng, 8.0, SR)
    noisy = x + 0.05 * np.std(x) / 0.1 * synth.colored_noise(rng, len(x), -3)  # ~26 dB SNR
    assert not compare(noisy, x, SR).flags(thr)
    from scipy import signal as sg
    b, a = sg.butter(2, 3000 / (SR / 2))  # bandwidth-limited phone mic: same notes, different tone
    assert not compare(sg.lfilter(b, a, x).astype(np.float32), x, SR).flags(thr)
    assert not compare(0.2 * x, x, SR).flags(thr)  # level change only


def test_note_checker_edge_cases():
    thr = DEFAULTS
    x = synth.instrument(np.random.default_rng(3), 3.0, SR)
    z = np.zeros_like(x)
    for a, b in [(z, x), (x, z), (x[:1000], x[:1000]), (x, x[: len(x) // 2])]:  # silent / tiny / mismatched length
        s = compare(a, b, SR)
        assert np.isfinite(s.score(thr))
    assert compare(z, z, SR).flags(thr) == []
    assert compare(x, x, 16000).score(thr) >= 0  # any sample rate


def test_load_thresholds_reads_scales(tmp_path):
    f = tmp_path / "t.yaml"
    f.write_text("thresholds:\n  score: 2.5\n  scales: {rAd: 0.5}\n")
    thr = load_thresholds(f)
    assert thr["score"] == 2.5 and thr["scales"]["rAd"] == 0.5 and thr["scales"]["lag"] == 6.0
    assert load_thresholds(tmp_path / "missing.yaml")["score"] > 0


def test_calibrate_synthetic_smoke(tmp_path):
    from studio_sound.eval.calibrate import calibrate
    cfg = load_config(ROOT / "configs/experiments/sim_review.yaml", ["audio.segment_seconds=4.0"])
    rep = calibrate(cfg, 25, synthetic=True, quiet=True)
    assert rep["thresholds"]["score"] > 0 and set(rep["thresholds"]["scales"]) >= {"lag", "rAd", "tex"}
    assert set(rep["calibration"]["detection_rate"]) == {"pitch", "move", "delete", "add", "shift"}
    assert rep["calibration"]["faithful_false_flag_rate"] <= 0.1


def test_cli_entry(pairs, tmp_path):
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-m", "studio_sound.eval", "--pred", str(pairs / "clean"),
                        "--ref", str(pairs / "clean"), "--out", str(tmp_path)], cwd=ROOT, capture_output=True,
                       text=True)
    assert r.returncode == 0, r.stderr
    assert "mean_fwssnr" in r.stdout
