"""Evaluation harness: one command for every metric.

    python -m studio_sound.eval --pred DIR [--ref DIR] [--input DIR] [--out DIR] [--extras fad,audiobox,...]

Files are matched by name after stripping a known suffix (_pred, _target, _clean,
_degraded, _input, _ref, _out), so outputs/sim_review/000_degraded.wav matches
000_target.wav.

- With --ref: reference metrics (metrics.py) per clip.
- Note-change checker: compares --pred against --input (the recording that was
  restored). Without --input it compares against --ref.
- Without --ref: only no-reference measures (Audiobox PQ if installed) + note check.
Writes per_clip.csv and summary.json to --out (default: <pred>/eval).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

from studio_sound.eval import extras
from studio_sound.eval.metrics import REFERENCE_METRICS
from studio_sound.eval.notecheck import compare, load_thresholds
from studio_sound.sim.dsp import resample

AUDIO_EXT = {".wav", ".flac", ".ogg", ".mp3"}
_SUFFIX = re.compile(r"[_-](pred|target|clean|degraded|noisy|input|ref|out|enhanced)$", re.I)


def clip_key(path: Path) -> str:
    return _SUFFIX.sub("", path.stem)


def index_dir(d: Path | None) -> dict[str, Path]:
    if d is None:
        return {}
    files = sorted(p for p in d.rglob("*") if p.suffix.lower() in AUDIO_EXT)
    out: dict[str, Path] = {}
    for p in files:
        out.setdefault(clip_key(p), p)
    return out


def load(path: Path, sr: int | None = None) -> tuple[np.ndarray, int]:
    x, fsr = sf.read(str(path), dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if sr and fsr != sr:
        return resample(x, fsr, sr), sr
    return x, fsr


def evaluate(pred_dir: Path, ref_dir: Path | None = None, input_dir: Path | None = None,
             out_dir: Path | None = None, extra: tuple[str, ...] = (), thresholds: dict | None = None,
             quiet: bool = False) -> dict:
    preds, refs, inputs = index_dir(pred_dir), index_dir(ref_dir), index_dir(input_dir)
    if not preds:
        raise FileNotFoundError(f"no audio in {pred_dir}")
    if ref_dir and not (set(preds) & set(refs)):
        raise ValueError(f"no file names in common between {pred_dir} and {ref_dir}")
    thr = thresholds or load_thresholds()
    rows = []
    for key, pp in preds.items():
        pred, sr = load(pp)
        row: dict = {"clip": key}
        ref = load(refs[key], sr)[0] if key in refs else None
        if ref is not None:
            for name, (fn, _) in REFERENCE_METRICS.items():
                row[name] = round(fn(pred, ref, sr), 4)
            if "zimtohrli" in extra:
                row["zimtohrli"] = extras.zimtohrli(pred, ref, sr)
            if "visqol" in extra:
                row["visqol"] = extras.visqol(pred, ref, sr)
        if "audiobox" in extra:
            row["audiobox_pq"] = extras.audiobox_pq(pp)
        basis = load(inputs[key], sr)[0] if key in inputs else ref
        if basis is not None:
            s = compare(basis, pred, sr)
            row.update(chroma_drift=round(s.chroma_drift, 4), onset_drift=round(s.onset_drift, 4),
                       lag_ms=round(s.lag_ms, 2), note_flags="|".join(s.flags(thr)))
        rows.append(row)

    summary: dict = {"n_clips": len(rows), "pred": str(pred_dir), "ref": str(ref_dir) if ref_dir else None,
                     "input": str(input_dir) if input_dir else None, "note_check_thresholds": thr}
    cols = list(dict.fromkeys(k for r in rows for k in r))
    for c in cols:
        vals = [r[c] for r in rows if isinstance(r.get(c), (int, float)) and r[c] is not None]
        if vals and c != "clip":
            summary[f"mean_{c}"] = round(float(np.mean(vals)), 4)
    if any("note_flags" in r for r in rows):
        flagged = [r["clip"] for r in rows if r.get("note_flags")]
        summary["note_flagged"] = len(flagged)
        summary["note_flagged_clips"] = flagged[:50]
    if "fad" in extra and ref_dir:
        summary["fad_clap"] = extras.fad(pred_dir, ref_dir)

    out_dir = out_dir or pred_dir / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "per_clip.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    if not quiet:
        for k, v in summary.items():
            if k.startswith("mean_") or k in ("n_clips", "note_flagged", "fad_clap"):
                print(f"{k:24s} {v}")
        print(f"written: {out_dir}/per_clip.csv, summary.json")
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Evaluate restored audio.")
    p.add_argument("--pred", type=Path, required=True, help="restored outputs")
    p.add_argument("--ref", type=Path, help="clean references (optional)")
    p.add_argument("--input", type=Path, help="the degraded inputs (for the note-change check)")
    p.add_argument("--out", type=Path)
    p.add_argument("--extras", default="", help="comma list: zimtohrli,visqol,audiobox,fad (need installs)")
    p.add_argument("--thresholds", type=Path, help="note-check thresholds YAML")
    args = p.parse_args(argv)
    thr = load_thresholds(args.thresholds) if args.thresholds else None
    s = evaluate(args.pred, args.ref, args.input, args.out, tuple(x for x in args.extras.split(",") if x), thr)
    return 0 if not math.isnan(s.get("mean_fwssnr", 0.0)) else 1


if __name__ == "__main__":
    sys.exit(main())
