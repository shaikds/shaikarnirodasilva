"""Optional metrics that need extra packages and model downloads (run on the cluster).

Each returns None when its package is missing, so the harness still runs without them.
UNTESTED: these packages and their models can't be installed in the cloud session, so
the wrappers follow each project's README and must be checked on the cluster first
(docs/questions.md).

- zimtohrli          pip install zimtohrli            (Google psychoacoustic distance; lower = closer)
- visqol            pip install visqol (or build google/visqol)   (MOS-LQO, 1–5)
- audiobox_pq       pip install audiobox_aesthetics  (Production Quality, no reference)
- fad (set level)   pip install fadtk               (Fréchet Audio Distance between two folders)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from studio_sound.sim.dsp import resample


def zimtohrli(pred, ref, sr) -> float | None:
    try:
        import zimtohrli as z
    except ImportError:
        return None
    zs = 48000
    return float(z.mos_from_signals(resample(ref, sr, zs), resample(pred, sr, zs))) if hasattr(z, "mos_from_signals") \
        else float(z.Pyohrli().distance(resample(ref, sr, zs), resample(pred, sr, zs)))


def visqol(pred, ref, sr) -> float | None:
    try:
        from visqol import visqol_lib_py
        from visqol.pb2 import similarity_result_pb2, visqol_config_pb2  # noqa: F401
    except ImportError:
        return None
    cfg = visqol_config_pb2.VisqolConfig()
    cfg.audio.sample_rate = 48000
    cfg.options.use_speech_scoring = False
    import os
    import visqol as vq
    cfg.options.svr_model_path = os.path.join(os.path.dirname(vq.__file__), "model", "libsvm_nu_svr_model.txt")
    api = visqol_lib_py.VisqolApi()
    api.Create(cfg)
    r = api.Measure(resample(ref, sr, 48000).astype(np.float64), resample(pred, sr, 48000).astype(np.float64))
    return float(r.moslqo)


_audiobox = None


def audiobox_pq(path: Path) -> float | None:
    global _audiobox
    try:
        from audiobox_aesthetics.infer import initialize_predictor
    except ImportError:
        return None
    if _audiobox is None:
        _audiobox = initialize_predictor()
    return float(_audiobox.forward([{"path": str(path)}])[0]["PQ"])


def fad(pred_dir: Path, ref_dir: Path, model: str = "clap-laion-music", indiv_csv: Path | None = None
        ) -> float | None:
    """Set-level FAD via the fadtk CLI (``fadtk MODEL BASELINE EVAL``); ``indiv_csv`` also
    writes per-clip FAD (fadtk ``--indiv``)."""
    import re
    import shutil
    import subprocess
    if shutil.which("fadtk") is None:
        return None
    cmd = ["fadtk", model, str(ref_dir), str(pred_dir)]
    if indiv_csv:
        cmd += ["--indiv", str(indiv_csv)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    m = re.findall(r"FAD.*?([-+]?\d+\.\d+)", r.stdout + r.stderr)
    return float(m[-1]) if r.returncode == 0 and m else None
