import subprocess
import sys
from pathlib import Path

from studio_sound.data import registry
from studio_sound.data.labels import has_music, looks_musical

ROOT = Path(__file__).resolve().parents[1]


def test_registry_entries_complete():
    names = [d.name for d in registry.DATASETS]
    assert len(names) == len(set(names))
    for d in registry.DATASETS:
        assert d.license and d.link.startswith("http") and d.sources, d.name
        assert d.role in {"clean", "noise", "rir", "mic_ir", "test", "checkpoint", "tool"}
        for s in d.sources:
            assert s.kind in {"zenodo", "hf", "url", "manual"}
            assert s.ref or s.kind == "manual"
            assert s.instructions or s.kind != "manual"


def test_brief_datasets_present():
    for n in ["medley_solos", "rawstems", "demand", "wham_noise", "fsd50k", "dns5_noise", "mit_ir", "dns5_rir",
              "micirp", "bs_roformer_sw", "a2sb"]:
        registry.get(n)


def test_licenses_md_up_to_date():
    r = subprocess.run([sys.executable, "scripts/make_licenses.py", "--check"], cwd=ROOT, capture_output=True,
                       text=True)
    assert r.returncode == 0, r.stdout


def test_music_filters():
    assert has_music("Guitar,Strum") and has_music(["Speech", "Female_singing"])
    assert not has_music("Vehicle_horn_and_car_horn_and_honking,Traffic_noise_and_roadway_noise")
    assert not has_music("Computer_keyboard,Typing")
    assert looks_musical("audioset_piano_0001") and looks_musical("Drum roll")
    assert not looks_musical("car_horn_street") and not looks_musical("dishwasher_kitchen")
