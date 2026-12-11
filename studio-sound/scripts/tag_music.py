"""Score every file of a noise dataset for music with an AudioSet tagger (AST), so the manifest can drop it.

    python scripts/tag_music.py wham_noise            # writes data/manifests/wham_noise.music.csv
    python -m studio_sound.data.manifest wham_noise   # then drops files scoring >= 0.3 (reason: music tagged)

Needs the `studio-eval` conda env (transformers). Uses the GPU if there is one. The score is the highest probability
among the AudioSet music/instrument classes on the first 10 s of the file: a rule-of-thumb cutoff, not a calibrated
probability. Resumable: files already in the output are skipped.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from scipy.signal import resample_poly
from transformers import AutoFeatureExtractor, ASTForAudioClassification

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio_sound.data.labels import has_music, is_music_label  # noqa: E402
from studio_sound.utils import data_root  # noqa: E402

MODEL = "MIT/ast-finetuned-audioset-10-10-0.4593"
TOKENS = re.compile(r"music|instrument|guitar|piano|keyboard|organ|drum|bass|cymbal|snare|violin|trumpet|saxophone|"
                    r"flute|synthesizer|string|brass|percussion|singing|harp|banjo|clarinet|cello|hi-hat|tambourine|"
                    r"sitar|ukulele|mandolin", re.I)


def load16(path: Path, seconds: float = 10.0) -> np.ndarray:
    x, sr = sf.read(str(path), frames=int(seconds * sf.info(str(path)).samplerate), dtype="float32", always_2d=True)
    x = x.mean(1)
    return resample_poly(x, 16000, sr).astype(np.float32) if sr != 16000 else x


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("dataset")
    p.add_argument("--manifests", type=Path, default=Path("data/manifests"))
    p.add_argument("--batch", type=int, default=16)
    args = p.parse_args()
    root = data_root()
    rows = list(csv.DictReader(open(args.manifests / f"{args.dataset}.csv")))
    out = args.manifests / f"{args.dataset}.music.csv"
    done = {r["path"] for r in csv.DictReader(open(out))} if out.exists() else set()
    todo = [r["path"] for r in rows if r["path"] not in done and (root / r["path"]).exists()]
    print(f"{len(rows)} files in the manifest, {len(done)} already scored, {len(todo)} to score", flush=True)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    fe = AutoFeatureExtractor.from_pretrained(MODEL)
    model = ASTForAudioClassification.from_pretrained(MODEL).eval().to(dev)
    id2 = {int(k): v for k, v in model.config.id2label.items()}
    music = [i for i, l in id2.items() if is_music_label(l.replace(" ", "_")) or has_music([l.replace(" ", "_")])
             or TOKENS.search(l)]
    print(f"{len(music)} music-related classes of {len(id2)}; device {dev}", flush=True)
    new = not out.exists()
    with open(out, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["path", "music_score", "top_label"])
        for i in range(0, len(todo), args.batch):
            chunk = todo[i:i + args.batch]
            ok, wavs = [], []
            for rel in chunk:
                try:
                    wavs.append(load16(root / rel))
                    ok.append(rel)
                except Exception as e:  # unreadable file: leave it unscored
                    print("skip", rel, e, file=sys.stderr)
            if not wavs:
                continue
            with torch.no_grad():
                inp = fe(wavs, sampling_rate=16000, return_tensors="pt").to(dev)
                pr = torch.sigmoid(model(**inp).logits).cpu().numpy()
            for rel, q in zip(ok, pr):
                top = int(np.argmax(q))
                w.writerow([rel, round(float(q[music].max()), 4), id2[top]])
            f.flush()
            if (i // args.batch) % 50 == 0:
                print(f"  {i + len(chunk)}/{len(todo)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
