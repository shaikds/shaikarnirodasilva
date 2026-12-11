import hashlib
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from studio_sound.data import download as dl
from studio_sound.data.registry import GB, Dataset, Source


@pytest.fixture(autouse=True)
def not_cloud(monkeypatch):
    """Tests run in the cloud session; pretend we're on the cluster unless a test says otherwise."""
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.delenv("CCR_AGENT_PROXY_ENABLED", raising=False)


def _md5(b):
    return "md5:" + hashlib.md5(b).hexdigest()


def test_http_download_resume_and_checksum(http_dir, tmp_path):
    srv, url = http_dir
    data = bytes(range(256)) * 4000
    (srv / "f.bin").write_bytes(data)
    dest = tmp_path / "out" / "f.bin"
    dest.parent.mkdir()
    (dest.parent / "f.bin.part").write_bytes(data[:12345])  # interrupted earlier
    dl.http_download(f"{url}/f.bin", dest, len(data), _md5(data), quiet=True)
    assert dest.read_bytes() == data
    assert not (dest.parent / "f.bin.part").exists()
    # second call is a no-op on a complete file
    dl.http_download(f"{url}/f.bin", dest, len(data), _md5(data), quiet=True)


def test_checksum_mismatch_raises(http_dir, tmp_path):
    srv, url = http_dir
    (srv / "f.bin").write_bytes(b"hello")
    with pytest.raises(ValueError, match="mismatch"):
        dl.http_download(f"{url}/f.bin", tmp_path / "f.bin", 5, _md5(b"other"), quiet=True)


def test_safe_extract_zip_tar_and_traversal(tmp_path):
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("d/x.txt", "x")
    dl.safe_extract(z, tmp_path / "out")
    assert (tmp_path / "out/d/x.txt").read_text() == "x"

    t = tmp_path / "b.tar.gz"
    with tarfile.open(t, "w:gz") as f:
        info = tarfile.TarInfo("y.txt")
        info.size = 1
        f.addfile(info, io.BytesIO(b"y"))
    dl.safe_extract(t, tmp_path / "out")
    assert (tmp_path / "out/y.txt").read_text() == "y"

    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as f:
        f.writestr("../../escape.txt", "no")
    with pytest.raises(ValueError, match="unsafe"):
        dl.safe_extract(evil, tmp_path / "out2")


def test_zip_part_detection():
    assert dl.is_zip_part("FSD50K.dev_audio.z01")
    assert not dl.is_zip_part("FSD50K.dev_audio.zip")
    assert dl.is_archive("x.tar.bz2") and not dl.is_archive("meta.csv")


def test_size_guard():
    ds = Dataset("big", "Big", "noise", "CC0", "http://x", (), size_gb=60)
    with pytest.raises(dl.DownloadRefused, match="50 GB"):
        dl.check_size(ds, 60 * GB, allow_large=False)
    dl.check_size(ds, 60 * GB, allow_large=True)
    dl.check_size(ds, 10 * GB, allow_large=False)
    with pytest.raises(dl.DownloadRefused, match="size unknown"):
        dl.check_size(ds, None, allow_large=False)


def test_zenodo_plan_filters_files():
    rec = {"files": [
        {"key": "A_48k.zip", "size": 10, "checksum": "md5:aa", "links": {"self": "u1"}},
        {"key": "A_16k.zip", "size": 5, "checksum": "md5:bb", "links": {"self": "u2"}},
        {"key": "readme.txt", "size": 1, "checksum": "md5:cc", "links": {"self": "u3"}},
    ]}
    items = dl.plan_zenodo(Source("zenodo", "1", files=("*_48k.zip",)), fetch_json=lambda u: rec)
    assert [i.name for i in items] == ["A_48k.zip"] and items[0].size == 10


def test_end_to_end_zenodo_like(http_dir, tmp_path):
    srv, url = http_dir
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as f:
        f.writestr("ENV/ch01.wav", "fake")
    (srv / "ENV_48k.zip").write_bytes(buf.getvalue())
    (srv / "meta.csv").write_bytes(b"a,b\n")
    rec = {"files": [
        {"key": "ENV_48k.zip", "size": len(buf.getvalue()), "checksum": _md5(buf.getvalue()),
         "links": {"self": f"{url}/ENV_48k.zip"}},
        {"key": "meta.csv", "size": 4, "checksum": _md5(b"a,b\n"), "links": {"self": f"{url}/meta.csv"}},
    ]}
    ds = Dataset("toy", "Toy", "noise", "CC0", "http://x", (Source("zenodo", "1"),), size_gb=0.001,
                 extra={"extract_subdir": True})
    dl.download(ds, tmp_path / "data", fetch_json=lambda u: rec, quiet=True)
    raw = tmp_path / "data/toy/raw"
    assert (raw / "ENV_48k/ENV/ch01.wav").exists()
    assert (raw / "meta.csv").exists()
    assert (tmp_path / "data/toy/archives/ENV_48k.zip").exists()


def test_refuses_in_cloud_session(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    ds = Dataset("toy", "Toy", "noise", "CC0", "http://x", (Source("url", "http://127.0.0.1:9/x.zip"),), size_gb=0.1)
    with pytest.raises(dl.DownloadRefused, match="cloud session"):
        dl.download(ds, tmp_path, quiet=True)
    dl.download(ds, tmp_path, dry_run=True, quiet=True)  # dry run is allowed


def test_manual_only_dataset_prints_instructions(capsys, tmp_path):
    ds = Dataset("m", "M", "clean", "x", "http://x", (Source("manual", instructions="do the thing"),))
    assert dl.download(ds, tmp_path) == []
    assert "do the thing" in capsys.readouterr().out


def test_hf_archives_one_at_a_time(tmp_path, monkeypatch):
    """RawStems-style repo: only the matching zips, extracted and deleted one by one; re-runs skip."""
    import sys
    import types

    def make_zip(path, member):
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(member, b"RIFF....")

    fetched = []

    def hf_hub_download(repo, name, repo_type, local_dir):
        fetched.append(name)
        p = Path(local_dir) / name
        make_zip(p, f"Artist|Song{len(fetched)}/Rhy/DK/01_Kick.flac")
        return str(p)

    class HfApi:
        def list_repo_files(self, repo, repo_type):
            return ["README.md", "RawStems_1.zip", "RawStems_2.zip", "msr_test_set.zip"]

    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(HfApi=HfApi, hf_hub_download=hf_hub_download))
    ds = Dataset("rs", "RS", "clean", "x", "u", (Source("hf", "o/rs", repo_type="dataset", files=("RawStems_*.zip",)),),
                 extra={"hf_archives": True, "delete_archives": True})
    base = tmp_path / "rs"
    dl.hf_archives(ds, ds.sources[0], base, quiet=True)
    assert fetched == ["RawStems_1.zip", "RawStems_2.zip"]          # never the test set
    assert (base / "raw/Artist|Song1/Rhy/DK/01_Kick.flac").exists()
    assert (base / "raw/Artist|Song2/Rhy/DK/01_Kick.flac").exists()
    assert not list((base / "archives").glob("*.zip"))               # deleted after extraction
    dl.hf_archives(ds, ds.sources[0], base, quiet=True)
    assert fetched == ["RawStems_1.zip", "RawStems_2.zip"]          # re-run: nothing downloaded again


def test_parallel_download_with_resume(http_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "PAR_CHUNK", 1000)
    srv, url = http_dir
    data = bytes(range(256)) * 400                     # 102,400 bytes -> 103 chunks
    (srv / "f.bin").write_bytes(data)
    dest = tmp_path / "out" / "f.bin"
    dest.parent.mkdir()
    # left by an earlier single-stream run: first 5,500 bytes
    (dest.parent / "f.bin.part").write_bytes(data[:5500])
    dl.http_download(f"{url}/f.bin", dest, None, _md5(data), quiet=True, connections=4)  # size found by HEAD
    assert dest.read_bytes() == data
    assert not list(dest.parent.glob("f.bin.part*"))


def test_parallel_download_resumes_from_sidecar(http_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "PAR_CHUNK", 1000)
    srv, url = http_dir
    data = bytes(range(256)) * 400
    (srv / "f.bin").write_bytes(data)
    dest = tmp_path / "f.bin"
    part = tmp_path / "f.bin.part"
    buf = bytearray(len(data))
    buf[0:3000] = data[0:3000]                         # chunks 0-2 downloaded
    part.write_bytes(bytes(buf))
    (tmp_path / "f.bin.part.done").write_text("[0, 1, 2]")
    calls = []
    real = dl._fetch_range
    monkeypatch.setattr(dl, "_fetch_range", lambda u, fd, a, b, tries=6: (calls.append(a), real(u, fd, a, b, tries))[1])
    dl.http_download(f"{url}/f.bin", dest, len(data), _md5(data), quiet=True, connections=3)
    assert dest.read_bytes() == data
    assert 0 not in calls and 2000 not in calls and 3000 in calls


def test_parallel_download_bad_checksum_keeps_error(http_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "PAR_CHUNK", 1000)
    srv, url = http_dir
    (srv / "f.bin").write_bytes(b"x" * 5000)
    with pytest.raises(ValueError, match="mismatch"):
        dl.http_download(f"{url}/f.bin", tmp_path / "f.bin", 5000, _md5(b"y"), quiet=True, connections=2)
