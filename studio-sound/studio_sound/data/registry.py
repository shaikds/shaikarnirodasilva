"""Every dataset and checkpoint the project touches: where it comes from, its license,
and how to download it. Single source of truth for the download CLI, the manifest
builder and ``docs/LICENSES.md`` (regenerate with ``python scripts/make_licenses.py``).

``verified`` is False where the license or download location could not be confirmed
from the dataset's own page; check it on the cluster before relying on it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

GB = 1024**3

# Roles
CLEAN, NOISE, RIR, MIC_IR, TEST, CHECKPOINT, TOOL = (
    "clean", "noise", "rir", "mic_ir", "test", "checkpoint", "tool",
)


@dataclass(frozen=True)
class Source:
    """How to fetch a dataset.

    kind:
      ``zenodo``  ref = record id; ``files`` = glob patterns of file keys (empty = all)
      ``hf``      ref = repo id; ``repo_type`` dataset|model; ``files`` = allow patterns
      ``url``     ref = direct URL; ``checksum`` = "md5:..." or "sha1:..." (optional)
      ``manual``  no automatic download; ``instructions`` says what to do
    """

    kind: str
    ref: str = ""
    files: tuple[str, ...] = ()
    repo_type: str = "dataset"
    checksum: str = ""
    extract: bool = True
    instructions: str = ""


@dataclass(frozen=True)
class Dataset:
    name: str
    title: str
    role: str
    license: str
    link: str                    # homepage / dataset card
    sources: tuple[Source, ...]
    size_gb: float | None = None  # approximate download size, for the 50 GB guard
    verified: bool = True
    notes: str = ""
    phase1: bool = True           # downloaded in phase 1 task 2
    extra: dict = field(default_factory=dict)


# Direct links listed in microsoft/DNS-Challenge download-dns-challenge-5-noise-ir.sh
DNS5_URL = "https://dnschallengepublic.blob.core.windows.net/dns5archive/V5_training_dataset"

DATASETS: tuple[Dataset, ...] = (
    # ---- clean targets ----
    Dataset(
        "medley_solos", "Medley-solos-DB", CLEAN, "CC BY 4.0",
        "https://zenodo.org/records/3464194",
        (Source("zenodo", "3464194"),),
        size_gb=2.0,
        notes="16 kHz reproduction run (task 5). 21,572 clips of 2.97 s at 22.05 kHz, official train/val/test "
              "split in the metadata CSV. Drop 'distorted electric guitar'.",
    ),
    Dataset(
        "rawstems", "RawStems", CLEAN,
        "Annotations: open (see card). Audio: Mixing Secrets multitracks, rights stay with the artists; "
        "free for academic/research use only",
        "https://huggingface.co/datasets/yongyizang/RawStems",
        (Source("hf", "yongyizang/RawStems", repo_type="dataset", files=("RawStems_*.zip",)),),
        size_gb=187.5, verified=True,
        extra={"hf_archives": True, "delete_archives": True},
        notes="Main clean targets, 578 songs / 354 h. Six zips of ~31 GB (187.5 GB, checked 2026-12-04): over "
              "the 50 GB limit, ask before the download. Fetched and extracted one zip at a time, each deleted "
              "after extraction (peak disk ~220 GB). The repo's msr_test_set.zip (26 GB, real-world TEST set) "
              "is not fetched here. Layout: <Artist|Song>/<Group>/<Sub>/NN_Name.flac, one file per mic (drums "
              "too). Drop vocals, room mics, FX and distorted tracks. "
              "PUBLISHING WEIGHTS TRAINED ON IT IS AN OPEN DECISION FOR THE PROJECT OWNER.",
    ),
    Dataset(
        "moisesdb", "MoisesDB", CLEAN, "Moises research license (non-commercial)",
        "https://github.com/moises-ai/moises-db",
        (Source("manual", instructions="Request access at https://music.ai/research/ and download the archive; "
                                       "unpack to $STUDIO_DATA/moisesdb/raw."),),
        size_gb=83.0, verified=False, phase1=False,
        notes="Extra clean targets; stems may contain effects: filter.",
    ),
    Dataset(
        "guitarset", "GuitarSet", CLEAN, "CC BY 4.0", "https://zenodo.org/records/3371780",
        (Source("zenodo", "3371780", files=("audio_mono-mic.zip",)),),
        size_gb=1.0, verified=False, phase1=False, notes="Solo acoustic guitar, ~3 h.",
    ),
    Dataset(
        "urmp", "URMP", CLEAN, "Research use (no explicit license found)",
        "https://labsites.rochester.edu/air/projects/URMP.html",
        (Source("manual", instructions="Download URMP from the project page; unpack to $STUDIO_DATA/urmp/raw."),),
        size_gb=12.5, verified=False, phase1=False, notes="Separately recorded strings and winds, ~1 h.",
    ),
    Dataset(
        "spheres", "Spheres", CLEAN, "CC BY-SA 4.0", "https://zenodo.org/records/17347681",
        (Source("zenodo", "17347681", files=("*Multichannel.zip", "*RIRs.zip")),),
        size_gb=25.3, verified=True, phase1=False,
        notes="Orchestra close mics and solos (Multichannel 25.25 GB) + room measurements (RIRs 0.02 GB). Open on Zenodo "
              "(checked 2026-12-11), not manual. Skipped: ClapsAndSweeps 18.56 GB, StereoMix 2.8 GB (ensemble mixes, not stems).",
    ),
    # ---- noise ----
    Dataset(
        "demand", "DEMAND", NOISE, "CC BY-SA 3.0", "https://zenodo.org/records/1227121",
        (Source("zenodo", "1227121", files=("*_48k.zip", "*_16k.zip")),),
        size_gb=6.0,
        notes="Used by the DSME reproduction protocol (task 5). 16 environments; no music classes.",
        extra={"extract_subdir": True},
    ),
    Dataset(
        "wham_noise", "WHAM! noise", NOISE, "CC BY-NC 4.0", "http://wham.whisper.ai/",
        (Source("url", "https://my-bucket-a8b4b49c25c811ee9a7e8bba05fa24c7.s3.amazonaws.com/wham_noise.zip"),),
        size_gb=17.6, verified=False,
        notes="Urban ambience (cafes, bars, parks), speech removed. 16 kHz zip; a 48 kHz version exists. "
              "Download URL is from memory, not confirmed: check it on the WHAM! site before downloading.",
    ),
    Dataset(
        "fsd50k", "FSD50K", NOISE,
        "CC BY 4.0 (dataset); per clip CC0 / CC BY / CC BY-NC / Sampling+ (recorded per row in the manifest)",
        "https://zenodo.org/records/4060432",
        (Source("zenodo", "4060432"),),
        size_gb=31.0,
        notes="Exclude every Music / instrument / singing label (see studio_sound/data/labels.py). "
              "Audio comes as split zips; the downloader joins them.",
    ),
    Dataset(
        "dns5_noise", "DNS Challenge 5 noise (fullband)", NOISE, "CC BY 4.0 (data), MIT (code)",
        "https://github.com/microsoft/DNS-Challenge",
        tuple(Source("url", f"{DNS5_URL}/noise_fullband/datasets_fullband.noise_fullband.{part}.tar.bz2")
              for part in [f"audioset_{i:03d}" for i in range(7)] + ["freesound_000", "freesound_001"]),
        size_gb=39.0, verified=False,
        notes="9 archives, ~39 GB compressed (per Microsoft's download-dns-challenge-5-noise-ir.sh), more unpacked. "
              "Includes AudioSet-derived clips: run the music-label filter on file names.",
    ),
    # ---- room impulse responses ----
    Dataset(
        "mit_ir", "MIT IR Survey (Traer & McDermott 2016)", RIR, "CC BY 4.0 (per mirrors; confirm on the MIT page)",
        "https://mcdermottlab.mit.edu/Reverb/IR_Survey.html",
        (Source("url", "https://mcdermottlab.mit.edu/Reverb/IRMAudio/Audio.zip",
                checksum="sha1:de04f5be419c12f4f847f65d7ef8e2356b73aa38"),),
        size_gb=0.1, verified=False, notes="271 real IRs from everyday spaces. Cite the PNAS paper.",
    ),
    Dataset(
        "dns5_rir", "DNS Challenge 5 impulse responses", RIR, "CC BY 4.0 (SLR26 simulated, SLR28 real)",
        "https://github.com/microsoft/DNS-Challenge",
        (Source("url", f"{DNS5_URL}/datasets_fullband.impulse_responses_000.tar.bz2"),),
        size_gb=5.9, verified=False, notes="Simulated + real RIRs; also the DSME protocol's RIR source.",
    ),
    Dataset(
        "pra_rir", "Simulated shoebox RIRs (pyroomacoustics)", RIR, "Generated by this project; pyroomacoustics is MIT",
        "https://github.com/LCAV/pyroomacoustics",
        (Source("manual", instructions="Generate on the cluster (CPU only, no download): "
                                       "python scripts/make_pra_rirs.py --n 3000"),),
        size_gb=1.5, notes="Image-source shoebox rooms, RT60 0.2-1.2 s, distance 0.3-5 m.",
    ),
    # ---- microphone / device IRs ----
    Dataset(
        "micirp", "MicIRP (Microphone Impulse Response Project)", MIC_IR, "CC BY-SA 4.0",
        "https://micirp.blogspot.com/p/about-micirp.html",
        (Source("manual", instructions="Download the 66 IR WAVs from micirp.blogspot.com; unpack to "
                                       "$STUDIO_DATA/micirp/raw."),),
        size_gb=0.05, notes="66 devices, measured in a booth. Credit MicIRP and Xaudia.com.",
    ),
    # ---- real-world test sets (never train) ----
    Dataset(
        "ccf_aatc_2026", "CCF-AATC 2026 Track 1", TEST, "Unknown: check the challenge terms",
        "https://arxiv.org/abs/2610.15464",
        (Source("manual", instructions="Register for the challenge data; unpack to $STUDIO_DATA/ccf_aatc_2026/raw."),),
        verified=False, phase1=False, notes="16 kHz, timing offsets: align before scoring. Testing only.",
    ),
    Dataset(
        "solos", "Solos", TEST, "Unknown: YouTube videos, rights stay with uploaders",
        "https://arxiv.org/abs/2006.07931",
        (Source("manual", instructions="Fetch the video list from the Solos repo; download on the cluster."),),
        verified=False, phase1=False, notes="13 instruments, real recordings. Testing only.",
    ),
    Dataset(
        "msr_blind", "MSR Challenge blind test set", TEST, "Unknown: check the challenge terms",
        "https://arxiv.org/abs/2601.04343",
        (Source("manual", instructions="Get it from the MSR Challenge organizers."),),
        verified=False, phase1=False, notes="Real damaged recordings (live, FM radio). Testing only.",
    ),
    # ---- checkpoints and tools ----
    Dataset(
        "bs_roformer_sw", "BS-RoFormer-SW checkpoint", CHECKPOINT,
        "CC BY-NC-SA 4.0 per the brief; the original HF card listed 'unknown'",
        "https://huggingface.co/enerjazzer/BS-ROFO-SW-Fixed",
        (Source("hf", "enerjazzer/BS-ROFO-SW-Fixed", repo_type="model", extract=False),),
        size_gb=0.7, verified=False,
        notes="6-stem separator, ~699 MB. Original host (jarredou) was deleted; keep a local copy.",
    ),
    Dataset(
        "a2sb", "A2SB (Audio-to-Audio Schrödinger Bridges)", CHECKPOINT,
        "Weights: NVIDIA OneWay Noncommercial License; code: NVIDIA Source Code License-NC",
        "https://github.com/NVIDIA/diffusion-audio-restoration",
        (Source("hf", "nvidia/audio_to_audio_schrodinger_bridge", repo_type="model", extract=False),),
        phase1=False, notes="Polisher v2 (later phase).",
    ),
    Dataset(
        "mert", "MERT-v1-95M", CHECKPOINT, "CC BY-NC 4.0", "https://huggingface.co/m-a-p/MERT-v1-95M",
        (Source("hf", "m-a-p/MERT-v1-95M", repo_type="model", extract=False),),
        verified=False, phase1=False, notes="Optional feature-loss ablation; runs at 24 kHz.",
    ),
    Dataset(
        "audiobox_aesthetics", "Audiobox Aesthetics", TOOL, "CC BY 4.0 (check repo)",
        "https://github.com/facebookresearch/audiobox-aesthetics",
        (Source("manual", instructions="pip install audiobox_aesthetics (task 4)."),),
        verified=False, phase1=False, notes="No-reference quality score for the real-world tier.",
    ),
    Dataset(
        "fadtk", "fadtk", TOOL, "MIT", "https://github.com/microsoft/fadtk",
        (Source("manual", instructions="pip install fadtk (task 4)."),),
        phase1=False, notes="FAD computation.",
    ),
)

BY_NAME = {d.name: d for d in DATASETS}


def get(name: str) -> Dataset:
    try:
        return BY_NAME[name]
    except KeyError:
        raise KeyError(f"unknown dataset {name!r}; known: {', '.join(BY_NAME)}") from None


WEIGHTS_PUBLICATION_FLAG = (
    "**Open decision for the project owner: may model weights trained on RawStems be published?** "
    "RawStems audio comes from the Mixing Secrets multitrack library; the artists keep the rights and the "
    "material is offered free for academic use. Neither the RawStems card (not reachable from the cloud session) "
    "nor the paper, as far as checked, says whether *trained weights* may be redistributed. "
    "Claude Code has not decided this. Options: (a) ask the RawStems authors / Mixing Secrets owner; "
    "(b) release weights under a non-commercial research license with a data statement; "
    "(c) release code + simulator only, with weights trained on clearer-licensed data (PRD fallback)."
)
