"""Build ``data/manifests/<name>.csv`` from a downloaded dataset. Runs on the cluster.

    python -m studio_sound.data.manifest medley_solos demand fsd50k mit_ir
    python -m studio_sound.data.manifest fsd50k --report-labels

Columns: path (relative to the data root), dataset, role, split, duration,
sample_rate, channels, license, group, label. Rows dropped by a filter go to
``<name>.excluded.csv`` with the reason, for review.

Splits: the dataset's official split where it has one; otherwise a stable hash of
the row's *group* (song, environment, uploader, room), so related clips never end
up on both sides of a split.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Iterator

import soundfile as sf

from studio_sound.data import registry
from studio_sound.data.labels import has_music, looks_musical
from studio_sound.data.registry import Dataset
from studio_sound.utils import MIX_SEP, data_root

AUDIO_EXT = {".wav", ".flac", ".mp3", ".ogg", ".aif", ".aiff"}
COLUMNS = ["path", "dataset", "role", "split", "duration", "sample_rate", "channels", "license", "group", "label"]
DEFAULT_RATIOS = {"clean": (0.9, 0.05, 0.05), "noise": (0.9, 0.05, 0.05), "rir": (0.8, 0.1, 0.1),
                  "mic_ir": (0.8, 0.1, 0.1), "test": (0.0, 0.0, 1.0)}


@dataclass
class Record:
    path: Path
    group: str
    label: str = ""
    split: str | None = None
    license: str | None = None
    excluded: str = ""  # reason; empty = keep
    mix: tuple[Path, ...] = ()  # several files summed into one source (a drum kit); ``path`` is the first of them


def _hash_u(key: str) -> float:
    return int(hashlib.sha1(key.encode()).hexdigest()[:12], 16) / 16**12


def _split_of(u: float, ratios: tuple[float, float, float]) -> str:
    if u < ratios[0]:
        return "train"
    return "val" if u < ratios[0] + ratios[1] else "test"


def hash_split(key: str, ratios: tuple[float, float, float] = (0.9, 0.05, 0.05)) -> str:
    """Deterministic train/val/test assignment from a string key."""
    return _split_of(_hash_u(key), ratios)


def hash_splits(name: str, groups, ratios: tuple[float, float, float] = (0.9, 0.05, 0.05)) -> dict[str, str]:
    """Split every group by hash, but never leave val or test empty when its ratio is above zero.

    With few groups (DEMAND has 18 environments) the plain hash can put every group in train, and then
    training stops at start-up because a pool has no test rows. In that case the train groups whose
    hash lies closest to the val/test boundary move over, in a fixed order, so the result stays
    deterministic. A dataset whose hash split already fills all three splits is unchanged.
    """
    u = {g: _hash_u(f"{name}:{g}") for g in groups}
    out = {g: _split_of(u[g], ratios) for g in u}
    for want, ratio in (("val", ratios[1]), ("test", ratios[2])):
        if ratio > 0 and want not in out.values():
            donors = sorted((g for g in out if out[g] == "train"), key=lambda g: (-u[g], g))
            if len(donors) >= 2:  # keep at least one group in train
                out[donors[0]] = want
    return out


def audio_files(root: Path) -> Iterator[Path]:
    for p in sorted(root.rglob("*")):
        if p.suffix.lower() in AUDIO_EXT and p.is_file() and not p.name.startswith("._"):
            yield p


# ---------------------------------------------------------------- adapters

def adapt_generic(ds: Dataset, raw: Path, group_by: str = "parent") -> Iterator[Record]:
    for p in audio_files(raw):
        rel = p.relative_to(raw)
        group = str(rel.with_suffix("")) if group_by == "file" else str(rel.parent)
        yield Record(p, group, label=str(rel.parent))


def adapt_ir(ds: Dataset, raw: Path) -> Iterator[Record]:
    # every IR is its own room/device: split per file so test rooms/mics are unseen
    yield from adapt_generic(ds, raw, group_by="file")


def adapt_medley(ds: Dataset, raw: Path, exclude=("distorted electric guitar",)) -> Iterator[Record]:
    meta = next(raw.rglob("Medley-solos-DB_metadata.csv"), None)
    if meta is None:
        raise FileNotFoundError(f"Medley-solos-DB_metadata.csv not found under {raw}")
    files = {p.name: p for p in audio_files(raw)}
    smap = {"training": "train", "validation": "val", "test": "test"}
    with open(meta, newline="") as f:
        for row in csv.DictReader(f):
            name = f"Medley-solos-DB_{row['subset']}-{row['instrument_id']}_{row['uuid4']}.wav"
            p = files.get(name)
            if p is None:
                continue
            inst = row["instrument"]
            yield Record(p, f"song{row['song_id']}", label=inst, split=smap.get(row["subset"], row["subset"]),
                         excluded="excluded instrument" if inst in exclude else "")


RAWSTEMS_DROP = re.compile(
    # whole words: short tokens that would hit inside other words
    r"(?:^|[^a-z])(voice|choir|bv|amb)(?:$|[^a-z])"
    # anywhere in a name: RawStems glues words together (LeadVox, DrumsRoomMono, KickFX)
    r"|(vocal|vox|room|ambien|wurst|trash|crush)"
    r"|(s?fx)\d*(?:$|[^a-z])")
# Distorted instruments are in scope since 2026-12-11 (guitar, bass...). Only distorted/amp-simulated *drum* stems stay
# out: they are effect buses, not something a phone would record.
RAWSTEMS_DRUM_EFFECT = re.compile(r"(?:^|[^a-z])dist(?:$|[^a-z])|distort|overdrive|fuzz|crunch|sansamp")
# RawStems' vocal group folder (Voc/LV, Voc/BV, Voc/GRP), including the 'oc' and 'VocLV' folder typos
RAWSTEMS_VOCAL_GROUP = re.compile(r"^v?oc(lv|bv|grp)?$")
# Drum kit: the microphones of one song's Rhy/DK folder are summed into one source (a phone hears the whole kit).
# Loops/fills are already whole-kit mixes and samples/triggers/percussion are not kit microphones: they stay separate.
KIT_FOLDER = "rhy/dk/"
KIT_MIC = re.compile(r"kick|snare|tom|hihat|hi_hat|hh\d*$|overhead|cymbal|ride|crash|floor|drums")
KIT_NOT_MIC = re.compile(r"loop|fill|sample|trig|clap|click|metronome|perc|shaker|tamb|bell|conga|bongo")
KIT_MIN_MICS = 2


def rawstems_exclusion(label: str) -> str:
    """Reason to drop a RawStems file (empty = keep). ``label`` is the path below the song folder."""
    low = label.lower().replace(" ", "_").replace("-", "_")
    if RAWSTEMS_VOCAL_GROUP.match(low.split("/")[0]):
        return "vocal group"
    m = RAWSTEMS_DROP.search(low)
    if m:
        return f"name matches '{next(g for g in m.groups() if g)}'"
    if low.startswith("rhy/") and RAWSTEMS_DRUM_EFFECT.search(low):
        return "distorted drum effect"
    return ""


def is_kit_mic(label: str) -> bool:
    low = label.lower().replace(" ", "_").replace("-", "_")
    name = re.sub(r"^\d+_", "", low.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    return low.startswith(KIT_FOLDER) and bool(KIT_MIC.search(name)) and not KIT_NOT_MIC.search(name)


def group_drum_kits(records: list[Record]) -> list[Record]:
    """Replace each song's kept drum-microphone stems by one summed 'kit' record (needs >= 2 microphones)."""
    by_song: dict[str, list[Record]] = {}
    for r in records:
        if not r.excluded and is_kit_mic(r.label):
            by_song.setdefault(r.group, []).append(r)
    kits = []
    for song, mics in by_song.items():
        if len(mics) < KIT_MIN_MICS:
            continue
        for r in mics:
            r.excluded = "summed into drum kit"
        paths = tuple(sorted(r.path for r in mics))
        kits.append(Record(paths[0], song, label="Rhy/DK/KIT",
                           license=mics[0].license, mix=paths))
    return records + kits


def adapt_rawstems(ds: Dataset, raw: Path) -> Iterator[Record]:
    """Group by song (first folder below any data/ or audio/ wrapper).

    Layout seen in the zips' file lists (2026-12-04): ``<Artist|Song>/<Group>/<Sub>/NN_Name.flac``,
    e.g. ``Hollowstate|Gravediggers/Rhy/DK/13_OverheadMono.flac``; groups Rhy, Gtr, Voc, Kbs, Orch,
    Bass/Bss, Synth, Misc. One file per microphone, drums included: a song's kit microphones are summed into one
    ``Rhy/DK/KIT`` record whose path column lists the files joined by a tab (MIX_SEP).
    """
    records: list[Record] = []
    for p in audio_files(raw):
        parts = list(p.relative_to(raw).parts)
        while len(parts) > 2 and parts[0].lower() in {"data", "audio", "stems", "rawstems"}:
            parts = parts[1:]
        song, label = parts[0], "/".join(parts[1:])
        records.append(Record(p, song, label=label, excluded=rawstems_exclusion(label)))
    yield from group_drum_kits(records)


def adapt_fsd50k(ds: Dataset, raw: Path) -> Iterator[Record]:
    gt = next(raw.rglob("FSD50K.ground_truth"), None)
    if gt is None:
        raise FileNotFoundError(f"FSD50K.ground_truth/ not found under {raw}")
    info: dict = {}
    for name in ("dev_clips_info_FSD50K.json", "eval_clips_info_FSD50K.json"):
        j = next(raw.rglob(name), None)
        if j:
            info.update(json.loads(j.read_text()))
    files = {p.stem: p for p in audio_files(raw)}
    for csv_name, default_split in (("dev.csv", None), ("eval.csv", "test")):
        with open(gt / csv_name, newline="") as f:
            for row in csv.DictReader(f):
                p = files.get(row["fname"])
                if p is None:
                    continue
                meta = info.get(row["fname"], {})
                split = default_split or {"train": "train", "val": "val"}.get(row.get("split", ""), "train")
                yield Record(p, f"uploader:{meta.get('uploader', row['fname'])}", label=row["labels"], split=split,
                             license=meta.get("license"),
                             excluded="musical label" if has_music(row["labels"]) else "")


def adapt_demand(ds: Dataset, raw: Path) -> Iterator[Record]:
    for p in audio_files(raw):
        env = p.parent.name
        rate = next((s for s in p.relative_to(raw).parts if s.endswith(("_16k", "_48k"))), "")
        yield Record(p, env, label=f"{env}{'/' + rate[-3:] if rate else ''}")


def adapt_wham(ds: Dataset, raw: Path) -> Iterator[Record]:
    smap = {"tr": "train", "cv": "val", "tt": "test"}
    for p in audio_files(raw):
        split = next((smap[s] for s in p.relative_to(raw).parts if s in smap), None)
        yield Record(p, p.stem, split=split)


def adapt_dns_noise(ds: Dataset, raw: Path) -> Iterator[Record]:
    for r in adapt_generic(ds, raw):
        if looks_musical(r.path.stem) or looks_musical(r.label):
            r.excluded = "music-like file name"
        yield r


ADAPTERS: dict[str, Callable[[Dataset, Path], Iterable[Record]]] = {
    "medley_solos": adapt_medley,
    "rawstems": adapt_rawstems,
    "fsd50k": adapt_fsd50k,
    "demand": adapt_demand,
    "wham_noise": adapt_wham,
    "dns5_noise": adapt_dns_noise,
    "dns5_rir": adapt_ir,
    "mit_ir": adapt_ir,
    "micirp": adapt_ir,
}


# ---------------------------------------------------------------- build

MUSIC_THRESHOLD = 0.3  # AST music score (rule of thumb, not a probability) at or above which a noise file is dropped


def load_music_scores(path: Path) -> dict[str, float]:
    """``<name>.music.csv`` written by scripts/tag_music.py: path (relative to the data root), music_score, top_label."""
    if not path.exists():
        return {}
    with open(path, newline="") as f:
        return {r["path"]: float(r["music_score"]) for r in csv.DictReader(f)}


def build(ds: Dataset, root: Path, out_dir: Path, music_threshold: float = MUSIC_THRESHOLD) -> dict:
    raw = root / ds.name / "raw"
    if not raw.is_dir():
        raise FileNotFoundError(f"{raw} does not exist; download {ds.name} first")
    adapter = ADAPTERS.get(ds.name, adapt_generic)
    ratios = DEFAULT_RATIOS.get(ds.role, (0.9, 0.05, 0.05))
    kept, dropped, errors = [], [], []
    records = list(adapter(ds, raw))
    scores = load_music_scores(out_dir / f"{ds.name}.music.csv") if ds.role == "noise" else {}
    for r in records:  # an audio tagger finds the music that file names and labels miss (WHAM!, DNS5)
        s = scores.get(r.path.relative_to(root).as_posix())
        if s is not None and s >= music_threshold and not r.excluded:
            r.excluded = f"music tagged ({s:.2f})"
    fallback = hash_splits(ds.name, {r.group for r in records if not r.split}, ratios)
    for r in records:
        row = {"path": MIX_SEP.join(q.relative_to(root).as_posix() for q in (r.mix or (r.path,))), "dataset": ds.name,
               "role": ds.role,
               "split": r.split or fallback[r.group],
               "license": r.license or ds.license, "group": r.group, "label": r.label}
        if r.excluded:
            dropped.append({**row, "reason": r.excluded})
            continue
        try:
            infos = [sf.info(str(q)) for q in (r.mix or (r.path,))]
            if len({i.samplerate for i in infos}) > 1:
                raise ValueError("members have different sample rates")
        except Exception as e:  # unreadable file: report, don't crash the whole build
            errors.append(f"{row['path']}: {e}")
            continue
        row.update(duration=round(min(i.frames / i.samplerate for i in infos), 4), sample_rate=infos[0].samplerate,
                   channels=max(i.channels for i in infos))
        kept.append(row)
    out_dir.mkdir(parents=True, exist_ok=True)
    _write(out_dir / f"{ds.name}.csv", kept, COLUMNS)
    _write(out_dir / f"{ds.name}.excluded.csv", dropped, COLUMNS[:4] + ["license", "group", "label", "reason"])
    summary = {"dataset": ds.name, "kept": len(kept), "excluded": len(dropped), "errors": len(errors),
               "hours": round(sum(r["duration"] for r in kept) / 3600, 2),
               "splits": dict(Counter(r["split"] for r in kept))}
    for e in errors[:20]:
        print(f"  unreadable: {e}", file=sys.stderr)
    return summary


def _write(path: Path, rows: list[dict], columns: list[str]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def report_labels(ds: Dataset, root: Path) -> None:
    counts: Counter = Counter()
    for r in ADAPTERS.get(ds.name, adapt_generic)(ds, root / ds.name / "raw"):
        for label in r.label.split(","):
            counts[label] += 1
    for label, n in sorted(counts.items()):
        print(f"{'DROP' if has_music(label) else 'keep'}  {n:6d}  {label}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build data/manifests/<name>.csv for downloaded datasets.")
    p.add_argument("names", nargs="+")
    p.add_argument("--root", type=Path, default=None, help="data root (default: $STUDIO_DATA or ./data)")
    p.add_argument("--out", type=Path, default=Path("data/manifests"))
    p.add_argument("--report-labels", action="store_true", help="print each label and keep/drop, then exit")
    args = p.parse_args(argv)
    root = args.root or data_root()
    status = 0
    for n in args.names:
        ds = registry.get(n)
        try:
            if args.report_labels:
                report_labels(ds, root)
            else:
                print(json.dumps(build(ds, root, args.out)))
        except FileNotFoundError as e:
            print(f"[{n}] {e}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
