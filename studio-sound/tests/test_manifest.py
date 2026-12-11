import csv

import pytest

from studio_sound.data import manifest as mf
from studio_sound.data import registry


def _read(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def test_hash_split_is_stable_and_proportional():
    assert mf.hash_split("song1") == mf.hash_split("song1")
    splits = [mf.hash_split(f"g{i}") for i in range(5000)]
    assert 0.87 < splits.count("train") / 5000 < 0.93
    assert set(splits) == {"train", "val", "test"}


def test_medley_manifest(tmp_path, write_wav):
    raw = tmp_path / "medley_solos/raw"
    rows = [("training", "flute", 3, 7, "aaa"), ("test", "distorted electric guitar", 1, 8, "bbb"),
            ("validation", "piano", 4, 9, "ccc")]
    raw.mkdir(parents=True)
    with open(raw / "Medley-solos-DB_metadata.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["subset", "instrument", "instrument_id", "song_id", "uuid4"])
        for r in rows:
            w.writerow(r)
            write_wav(raw / "audio" / f"Medley-solos-DB_{r[0]}-{r[2]}_{r[4]}.wav", seconds=65536 / 22050, sr=22050)
    s = mf.build(registry.get("medley_solos"), tmp_path, tmp_path / "manifests")
    assert s["kept"] == 2 and s["excluded"] == 1
    kept = _read(tmp_path / "manifests/medley_solos.csv")
    assert {r["split"] for r in kept} == {"train", "val"}
    assert all(abs(float(r["duration"]) - 2.972) < 1e-3 for r in kept)
    assert kept[0]["path"].startswith("medley_solos/raw/") and kept[0]["license"] == "CC BY 4.0"
    assert _read(tmp_path / "manifests/medley_solos.excluded.csv")[0]["label"] == "distorted electric guitar"


def test_fsd50k_drops_music_and_keeps_clip_license(tmp_path, write_wav):
    raw = tmp_path / "fsd50k/raw"
    gt = raw / "FSD50K.ground_truth"
    gt.mkdir(parents=True)
    (gt / "dev.csv").write_text("fname,labels,mids,split\n1,Dog,/m/x,train\n2,\"Guitar,Strum\",/m/y,val\n")
    (gt / "eval.csv").write_text("fname,labels,mids\n3,Rain,/m/z\n")
    meta = raw / "FSD50K.metadata"
    meta.mkdir()
    (meta / "dev_clips_info_FSD50K.json").write_text(
        '{"1": {"license": "http://creativecommons.org/publicdomain/zero/1.0/", "uploader": "u1"}}')
    for n, d in [("1", "dev"), ("2", "dev"), ("3", "eval")]:
        write_wav(raw / f"FSD50K.{d}_audio/{n}.wav")
    s = mf.build(registry.get("fsd50k"), tmp_path, tmp_path / "m")
    kept = {r["group"]: r for r in _read(tmp_path / "m/fsd50k.csv")}
    assert s["kept"] == 2 and s["excluded"] == 1
    assert kept["uploader:u1"]["license"].endswith("zero/1.0/") and kept["uploader:u1"]["split"] == "train"
    assert kept["uploader:3"]["split"] == "test"


def test_rawstems_groups_by_song_and_drops_vocals(tmp_path, write_wav):
    raw = tmp_path / "rawstems/raw"
    for rel in ["data/SongA/Guitar/Acoustic/gtr1.flac", "data/SongA/Vocals/Lead/vox.flac",
                "data/SongA/Drums/Room/room_l.flac", "data/SongB/Bass/bass_di.flac",
                "data/SongB/Guitar/Electric/dist_gtr.flac"]:
        write_wav(raw / rel)
    mf.build(registry.get("rawstems"), tmp_path, tmp_path / "m")
    kept = _read(tmp_path / "m/rawstems.csv")
    # distorted electric guitar is in scope since 2026-12-11: kept
    assert sorted(r["label"] for r in kept) == ["Bass/bass_di.flac", "Guitar/Acoustic/gtr1.flac",
                                                  "Guitar/Electric/dist_gtr.flac"]
    assert {r["group"] for r in kept} == {"SongA", "SongB"}
    assert len(_read(tmp_path / "m/rawstems.excluded.csv")) == 2


def test_group_never_straddles_splits(tmp_path, write_wav):
    raw = tmp_path / "demand/raw"
    for env in ["DKITCHEN", "OOFFICE", "STRAFFIC", "PCAFETER"]:
        for ch in range(3):
            write_wav(raw / f"{env}_16k/{env}/ch{ch:02d}.wav")
    mf.build(registry.get("demand"), tmp_path, tmp_path / "m")
    rows = _read(tmp_path / "m/demand.csv")
    by_group = {}
    for r in rows:
        by_group.setdefault(r["group"], set()).add(r["split"])
    assert len(by_group) == 4 and all(len(s) == 1 for s in by_group.values())


def test_ir_sets_split_per_file(tmp_path, write_wav):
    for i in range(30):
        write_wav(tmp_path / f"mit_ir/raw/Audio/h{i:03d}.wav", seconds=0.1, sr=32000)
    s = mf.build(registry.get("mit_ir"), tmp_path, tmp_path / "m")
    assert s["kept"] == 30 and len(s["splits"]) >= 2


def test_missing_raw_dir_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="download"):
        mf.build(registry.get("mit_ir"), tmp_path, tmp_path / "m")


# Names copied from the RawStems zips' file lists (2026-12-04): <Artist|Song>/<Group>/<Sub>/NN_Name.flac
@pytest.mark.parametrize("label,keep", [
    ("Rhy/DK/01_Kick.flac", True),
    ("Rhy/DK/13_OverheadMono.flac", True),
    ("Rhy/DK/23_KickSample.flac", True),
    ("Gtr/AG/03_AcousticGtr.flac", True),
    ("Kbs/PN/10_Piano.flac", True),
    ("Bass/11_BassDI.flac", True),
    ("Voc/LV/53_LeadVox_Singer1.flac", False),          # vocals in the Voc group (were kept before)
    ("Voc/BV/56_BackingVox01_Singer1.flac", False),
    ("oc/LV/01_Lead.flac", False),                      # folder typos in the dataset
    ("VocLV/01_Lead.flac", False),
    ("Rhy/DK/10_DrumsRoom.flac", False),                # room mics glued into one word
    ("Rhy/DK/12_DrumsRoomMonoFX.flac", False),
    ("Kbs/PN/PIANO ROOM-AR70-1081.L.flac", False),
    ("Rhy/DK/07_Ambience.flac", False),
    ("Rhy/DK/03_KickFX.flac", False),                   # effects
    ("Misc/35_SynthSFX1.flac", False),
    ("Gtr/EG/05_DistGtr.flac", True),                   # distorted instruments are in scope
    ("Gtr/EG/06_Overdrive_Lead.flac", True),
    ("Bass/12_BassFuzz.flac", True),
    ("Rhy/DK/14_DrumsSansamp.flac", False),             # distorted drum buses stay out
    ("Rhy/DK/09_DrumsWurstMic.flac", False),
])
def test_rawstems_filter_on_real_names(label, keep):
    assert (mf.rawstems_exclusion(label) == "") == keep


def test_drum_mics_are_summed_into_one_kit(tmp_path, write_wav):
    raw = tmp_path / "rawstems/raw"
    for name in ["01_Kick", "02_SnareUp", "03_SnareDown", "04_Tom1", "05_Overheads", "08_Loop1", "09_KickSample",
                 "10_DrumsRoom"]:
        write_wav(raw / f"Artist|SongA/Rhy/DK/{name}.flac")
    write_wav(raw / "Artist|SongA/Rhy/PERC/01_Tambourine.flac")
    write_wav(raw / "Artist|SongA/Bss/01_Bass.flac")
    write_wav(raw / "SongB/Rhy/DK/01_Kick.flac")   # a song with one mic only stays single-file
    mf.build(registry.get("rawstems"), tmp_path, tmp_path / "m")
    kept = {r["label"]: r for r in _read(tmp_path / "m/rawstems.csv")}
    kit = kept["Rhy/DK/KIT"]
    members = sorted(m.rsplit("/", 1)[-1] for m in kit["path"].split("\t"))
    assert members == ["01_Kick.flac", "02_SnareUp.flac", "03_SnareDown.flac", "04_Tom1.flac", "05_Overheads.flac"]
    # loops, samples and percussion stay separate; the room mic stays out
    assert {"Rhy/DK/08_Loop1.flac", "Rhy/DK/09_KickSample.flac", "Rhy/PERC/01_Tambourine.flac",
            "Bss/01_Bass.flac"} <= set(kept)
    assert not any(l.endswith("10_DrumsRoom.flac") for l in kept)
    assert [r["label"] for r in kept.values() if r["group"] == "SongB"] == ["Rhy/DK/01_Kick.flac"]  # lone kick kept
    excl = {r["label"]: r["reason"] for r in _read(tmp_path / "m/rawstems.excluded.csv")}
    assert excl["Rhy/DK/02_SnareUp.flac"] == "summed into drum kit"
    assert float(kit["duration"]) > 0 and int(kit["sample_rate"]) > 0


DEMAND_ENVS = ["DKITCHEN", "DLIVING", "DWASHING", "NFIELD", "NPARK", "NRIVER", "OHALLWAY", "OMEETING", "OOFFICE",
               "PCAFETER", "PRESTO", "PSTATION", "SCAFE", "SPSQUARE", "STRAFFIC", "TBUS", "TCAR", "TMETRO"]


def test_hash_splits_never_leave_val_or_test_empty():
    # The plain hash puts all 18 real DEMAND environments in train (the bug this guards against).
    assert {mf.hash_split(f"demand:{g}") for g in DEMAND_ENVS} == {"train"}
    out = mf.hash_splits("demand", DEMAND_ENVS)
    assert set(out.values()) == {"train", "val", "test"}
    assert list(out.values()).count("train") == len(DEMAND_ENVS) - 2
    assert out == mf.hash_splits("demand", reversed(DEMAND_ENVS))  # order-independent, so stable


def test_hash_splits_unchanged_when_hash_already_fills_all_splits():
    groups = [f"g{i}" for i in range(500)]
    assert mf.hash_splits("x", groups) == {g: mf.hash_split(f"x:{g}") for g in groups}


def test_hash_splits_respects_zero_ratios_and_tiny_inputs():
    assert set(mf.hash_splits("t", ["a", "b", "c"], (0.0, 0.0, 1.0)).values()) == {"test"}
    assert mf.hash_splits("t", ["only"]) == {"only": mf.hash_split("t:only")}


def test_noise_files_tagged_as_music_are_dropped(tmp_path, write_wav):
    for n in ("a", "b", "c"):
        write_wav(tmp_path / f"wham_noise/raw/wham_noise/tr/{n}.wav")
    m = tmp_path / "m"
    m.mkdir()
    (m / "wham_noise.music.csv").write_text("path,music_score,top_label\n"
                                             "wham_noise/raw/wham_noise/tr/a.wav,0.05,Speech\n"
                                             "wham_noise/raw/wham_noise/tr/b.wav,0.62,Guitar\n")
    mf.build(registry.get("wham_noise"), tmp_path, m)
    kept = [r["path"].rsplit("/", 1)[-1] for r in _read(m / "wham_noise.csv")]
    assert sorted(kept) == ["a.wav", "c.wav"]          # c has no score: kept
    assert _read(m / "wham_noise.excluded.csv")[0]["reason"].startswith("music tagged")
