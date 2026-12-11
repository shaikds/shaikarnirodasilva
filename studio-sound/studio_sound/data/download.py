"""Download datasets and checkpoints listed in ``registry.py``. Runs ON THE CLUSTER.

    python -m studio_sound.data.download --list
    python -m studio_sound.data.download medley_solos demand --dry-run
    python -m studio_sound.data.download medley_solos demand fsd50k mit_ir

Layout under ``$STUDIO_DATA``::

    <name>/archives/   downloaded zip/tar files (kept so re-runs skip them)
    <name>/raw/        extracted audio + metadata files

Safety:
- Refuses to download in a Claude Code cloud session (project rule: data lives on
  the cluster). ``--dry-run`` still works there.
- Refuses any single dataset over 50 GB unless ``--allow-large`` (ask the owner first).
- Resumes partial files, verifies md5/sha1 when known, blocks path traversal on extract.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from studio_sound.data import registry
from studio_sound.data.registry import GB, Dataset, Source
from studio_sound.utils import data_root

LARGE_LIMIT_BYTES = 50 * GB
ARCHIVE_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz")
CHUNK = 1 << 20
PAR_CHUNK = 32 << 20     # parallel download: bytes per range request
CONNECTIONS = int(os.environ.get("STUDIO_DL_CONNECTIONS", 8))  # parallel download: connections per file


class DownloadRefused(RuntimeError):
    pass


@dataclass
class FileItem:
    url: str
    name: str                 # file name inside archives/ or raw/
    size: int | None = None   # bytes, if known
    checksum: str = ""        # "md5:..." / "sha1:..."
    extract: bool = True


def in_cloud_session() -> bool:
    return bool(os.environ.get("CLAUDE_CODE_REMOTE") or os.environ.get("CCR_AGENT_PROXY_ENABLED"))


def is_archive(name: str) -> bool:
    return name.lower().endswith(ARCHIVE_SUFFIXES)


def is_zip_part(name: str) -> bool:
    """Extra volumes of a split zip: x.z01, x.z02, ..."""
    return len(name) > 4 and name[-4:-2].lower() == ".z" and name[-2:].isdigit()


# ---------------------------------------------------------------- planning

def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "studio-sound-downloader"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def plan_zenodo(src: Source, fetch_json: Callable[[str], dict] = _fetch_json) -> list[FileItem]:
    rec = fetch_json(f"https://zenodo.org/api/records/{src.ref}")
    items = []
    for f in rec.get("files", []):
        key = f["key"]
        if src.files and not any(fnmatch.fnmatch(key, pat) for pat in src.files):
            continue
        url = f.get("links", {}).get("self") or f"https://zenodo.org/records/{src.ref}/files/{key}?download=1"
        items.append(FileItem(url, key, f.get("size"), f.get("checksum", ""), src.extract))
    if not items:
        raise RuntimeError(f"zenodo record {src.ref}: no files match {src.files}")
    return items


def plan_url(src: Source) -> list[FileItem]:
    name = src.ref.rstrip("/").split("/")[-1].split("?")[0]
    return [FileItem(src.ref, name, None, src.checksum, src.extract)]


def hf_size(src: Source) -> int | None:
    try:
        from huggingface_hub import HfApi
    except ImportError:
        return None
    info = HfApi().repo_info(src.ref, repo_type=src.repo_type, files_metadata=True)
    sizes = [s.size or 0 for s in info.siblings
             if not src.files or any(fnmatch.fnmatch(s.rfilename, p) for p in src.files)]
    return sum(sizes)


def total_size(items: list[FileItem], ds: Dataset) -> int | None:
    if items and all(i.size is not None for i in items):
        return sum(i.size for i in items)  # type: ignore[misc]
    return int(ds.size_gb * GB) if ds.size_gb is not None else None


def check_size(ds: Dataset, size: int | None, allow_large: bool) -> None:
    if size is None:
        if not allow_large:
            raise DownloadRefused(
                f"{ds.name}: size unknown. Check it first (e.g. the dataset page), then re-run with "
                f"--allow-large if the owner agreed (rule: ask before any download over 50 GB).")
        return
    if size > LARGE_LIMIT_BYTES and not allow_large:
        raise DownloadRefused(
            f"{ds.name}: {size / GB:.1f} GB is over the 50 GB limit. Ask the project owner, then re-run with "
            f"--allow-large.")


# ---------------------------------------------------------------- transfer

def verify_checksum(path: Path, checksum: str) -> None:
    if not checksum:
        return
    algo, _, want = checksum.partition(":")
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    if h.hexdigest() != want.lower():
        raise ValueError(f"{path.name}: {algo} mismatch (got {h.hexdigest()}, want {want})")


def probe(url: str) -> tuple[int | None, bool]:
    """(size in bytes, server honours Range requests), from a 1-byte Range request; (None, False) if unknown.

    Not HEAD / Accept-Ranges: some servers (the DNS5 Azure host) support Range but never advertise it.
    """
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "studio-sound-downloader", "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.status == 206:
                total = r.headers.get("Content-Range", "").rpartition("/")[2]
                return (int(total) if total.isdigit() else None), True
            n = r.headers.get("Content-Length")
            return (int(n) if n else None), False
    except Exception:
        return None, False


def _fetch_range(url: str, fd: int, a: int, b: int, tries: int = 6) -> None:
    """Write bytes [a, b] of ``url`` at offset ``a`` of ``fd``; retries continue where they stopped."""
    pos, last = a, None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "studio-sound-downloader",
                                                       "Range": f"bytes={pos}-{b}"})
            with urllib.request.urlopen(req, timeout=60) as r:
                if r.status != 206:
                    raise IOError(f"server ignored Range (status {r.status})")
                while pos <= b:
                    block = r.read(min(CHUNK, b - pos + 1))
                    if not block:
                        raise IOError("connection closed early")
                    os.pwrite(fd, block, pos)
                    pos += len(block)
                return
        except (OSError, IOError) as e:
            last = e
            time.sleep(min(2 ** attempt, 20))
    raise IOError(f"range {a}-{b}: {last}")


def _parallel_download(url: str, part: Path, size: int, connections: int, quiet: bool) -> None:
    """Fill ``part`` with ``size`` bytes using several Range requests at once.

    Many servers cap each connection (the DNS5 host gives ~0.35 MB/s per connection from the cluster), so N
    connections are about N times faster. Finished chunks are recorded in ``part.done`` (JSON list) so an
    interrupted run resumes. A ``part`` left by the single-stream downloader counts as done up to its length.
    """
    done_file = part.with_name(part.name + ".done")
    n = -(-size // PAR_CHUNK)
    if done_file.exists() and part.exists():
        done = set(json.loads(done_file.read_text()))
    else:
        have = part.stat().st_size if part.exists() else 0
        done = set(range(min(have, size) // PAR_CHUNK))  # whole chunks already on disk
    fd = os.open(part, os.O_RDWR | os.O_CREAT)
    try:
        os.ftruncate(fd, size)
        lock = threading.Lock()
        t0, start_done = time.time(), len(done)

        def save():
            tmp = done_file.with_name(done_file.name + ".tmp")
            tmp.write_text(json.dumps(sorted(done)))
            tmp.replace(done_file)

        save()

        def work(i: int) -> None:
            a = i * PAR_CHUNK
            _fetch_range(url, fd, a, min(a + PAR_CHUNK, size) - 1)
            with lock:
                done.add(i)
                save()
                if not quiet:
                    mb = (len(done) - start_done) * PAR_CHUNK / 1e6 / max(time.time() - t0, 1e-9)
                    print(f"\r  {part.name[:-5]}: {len(done) * PAR_CHUNK / GB:6.2f} / {size / GB:.2f} GB "
                          f"({mb:.1f} MB/s)", end="", file=sys.stderr)

        todo = [i for i in range(n) if i not in done]
        with ThreadPoolExecutor(max_workers=max(1, connections)) as ex:
            for f in [ex.submit(work, i) for i in todo]:
                f.result()
        if not quiet and todo:
            print(file=sys.stderr)
    finally:
        os.close(fd)
    done_file.unlink(missing_ok=True)


def http_download(url: str, dest: Path, size: int | None = None, checksum: str = "", quiet: bool = False,
                  connections: int = CONNECTIONS) -> Path:
    """Download ``url`` to ``dest`` with resume (``dest.part`` + HTTP Range).

    With ``connections`` > 1 and a server that accepts Range requests, large files are fetched in parallel chunks.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if size is None or dest.stat().st_size == size:
            verify_checksum(dest, checksum)
            return dest
        dest.unlink()
    part = dest.with_name(dest.name + ".part")
    resuming_parallel = part.with_name(part.name + ".done").exists()
    if (connections > 1 or resuming_parallel) and (size is None or size >= 2 * PAR_CHUNK):
        real, ranges = probe(url)
        if size is None:
            size = real
        if ranges and size and size >= 2 * PAR_CHUNK and (real is None or real == size):
            _parallel_download(url, part, size, connections, quiet)
            verify_checksum(part, checksum)
            part.rename(dest)
            return dest
        if resuming_parallel:
            raise IOError(f"{dest.name}: server no longer accepts Range requests; delete {part.name} and retry")
    have = part.stat().st_size if part.exists() else 0
    if size is not None and have > size:
        part.unlink()
        have = 0
    if size is None or have < size:
        req = urllib.request.Request(url, headers={"User-Agent": "studio-sound-downloader"})
        if have:
            req.add_header("Range", f"bytes={have}-")
        with urllib.request.urlopen(req, timeout=120) as r:
            if have and r.status != 206:  # server ignored Range: start over
                have = 0
            with open(part, "ab" if have else "wb") as out:
                done = have
                for block in iter(lambda: r.read(CHUNK), b""):
                    out.write(block)
                    done += len(block)
                    if not quiet and size:
                        print(f"\r  {dest.name}: {done / GB:6.2f} / {size / GB:.2f} GB", end="", file=sys.stderr)
        if not quiet and size:
            print(file=sys.stderr)
    if size is not None and part.stat().st_size != size:
        raise IOError(f"{dest.name}: got {part.stat().st_size} bytes, expected {size}; re-run to resume")
    verify_checksum(part, checksum)
    part.rename(dest)
    return dest


# ---------------------------------------------------------------- extraction

def _check_member(out_dir: Path, member: str) -> None:
    target = (out_dir / member).resolve()
    if not target.is_relative_to(out_dir.resolve()):
        raise ValueError(f"unsafe path in archive: {member}")


def join_split_zip(first: Path) -> Path:
    """FSD50K-style split zip (x.zip + x.z01, x.z02 ...) → one joined zip (needs `zip`)."""
    parts = sorted(first.parent.glob(first.stem + ".z[0-9][0-9]"))
    if not parts:
        return first
    joined = first.with_name(first.stem + ".joined.zip")
    if not joined.exists():
        if shutil.which("zip") is None:
            raise RuntimeError("joining split zips needs the `zip` tool (e.g. `conda install zip`)")
        subprocess.run(["zip", "-q", "-s", "0", str(first), "--out", str(joined)], check=True)
    return joined


def safe_extract(archive: Path, out_dir: Path) -> None:
    marker = out_dir / f".extracted.{archive.name}"
    if marker.exists():
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        src = join_split_zip(archive)
        with zipfile.ZipFile(src) as z:
            for m in z.namelist():
                _check_member(out_dir, m)
            z.extractall(out_dir)
    else:
        with tarfile.open(archive) as t:
            for m in t.getmembers():
                _check_member(out_dir, m.name)
                if m.issym() or m.islnk():
                    raise ValueError(f"links not allowed in archive: {m.name}")
            try:
                t.extractall(out_dir, filter="data")
            except TypeError:  # Python without extraction filters
                t.extractall(out_dir)
    marker.touch()


def hf_archives(ds: Dataset, src: Source, base: Path, quiet: bool = False) -> list[Path]:
    """HF repos that ship audio as big archives (RawStems: 6 × 31 GB zips). One archive at a time:
    download, extract into raw/, and with ``extra['delete_archives']`` delete it before the next,
    so peak disk is the extracted audio plus one archive. Re-runs skip extracted archives."""
    from huggingface_hub import HfApi, hf_hub_download  # pip install huggingface_hub
    names = sorted(f for f in HfApi().list_repo_files(src.ref, repo_type=src.repo_type)
                   if not src.files or any(fnmatch.fnmatch(f, p) for p in src.files))
    raw = base / "raw"
    for name in names:
        if (raw / f".extracted.{Path(name).name}").exists():
            if not quiet:
                print(f"[{ds.name}] {name}: already extracted")
            continue
        if not quiet:
            print(f"[{ds.name}] {name}: downloading")
        archive = Path(hf_hub_download(src.ref, name, repo_type=src.repo_type, local_dir=str(base / "archives")))
        if not quiet:
            print(f"[{ds.name}] {name}: extracting")
        safe_extract(archive, raw)
        if ds.extra.get("delete_archives"):
            archive.unlink()
    return [raw]


# ---------------------------------------------------------------- per dataset

def plan(ds: Dataset, fetch_json: Callable[[str], dict] = _fetch_json) -> tuple[list[FileItem], int | None]:
    items: list[FileItem] = []
    hf_bytes = 0
    for src in ds.sources:
        if src.kind == "zenodo":
            items += plan_zenodo(src, fetch_json)
        elif src.kind == "url":
            items += plan_url(src)
        elif src.kind == "hf":
            n = hf_size(src)
            hf_bytes = None if n is None or hf_bytes is None else hf_bytes + n
    size = total_size(items, ds)
    if any(s.kind == "hf" for s in ds.sources):
        size = None if hf_bytes is None else (size or 0) + hf_bytes
        if size is None and ds.size_gb is not None:
            size = int(ds.size_gb * GB)
    return items, size


def download(ds: Dataset, root: Path, dry_run: bool = False, allow_large: bool = False,
             fetch_json: Callable[[str], dict] = _fetch_json, quiet: bool = False) -> list[Path]:
    manual = [s for s in ds.sources if s.kind == "manual"]
    for s in manual:
        print(f"[{ds.name}] manual step: {s.instructions}")
    if len(manual) == len(ds.sources):
        return []
    items, size = plan(ds, fetch_json)
    size_txt = "unknown size" if size is None else f"{size / GB:.2f} GB"
    print(f"[{ds.name}] {len(items)} file(s) + {sum(s.kind == 'hf' for s in ds.sources)} HF repo(s), {size_txt}")
    if dry_run:
        for it in items:
            print(f"  {it.name}  {it.url}")
        return []
    check_size(ds, size, allow_large)
    if in_cloud_session():
        raise DownloadRefused("refusing to download in a Claude Code cloud session: datasets are downloaded on "
                              "the cluster only (see CLAUDE.md). Use --dry-run here.")
    base = root / ds.name
    out: list[Path] = []
    for it in items:
        arch = it.extract and (is_archive(it.name) or is_zip_part(it.name))
        dest = (base / "archives" if arch else base / "raw") / it.name
        http_download(it.url, dest, it.size, it.checksum, quiet=quiet)
        out.append(dest)
    for p in out:  # extract after all parts (split zips) are present
        if p.parent.name == "archives" and is_archive(p.name):
            # extract_subdir: archives whose contents collide (DEMAND 16k/48k zips share folder names)
            dest = base / "raw" / p.name.split(".")[0] if ds.extra.get("extract_subdir") else base / "raw"
            safe_extract(p, dest)
    for src in ds.sources:
        if src.kind == "hf" and ds.extra.get("hf_archives"):
            out += hf_archives(ds, src, base, quiet=quiet)
        elif src.kind == "hf":
            from huggingface_hub import snapshot_download  # pip install huggingface_hub
            path = snapshot_download(src.ref, repo_type=src.repo_type, local_dir=str(base / "raw"),
                                     allow_patterns=list(src.files) or None)
            out.append(Path(path))
    print(f"[{ds.name}] done → {base / 'raw'}")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("names", nargs="*", help="dataset names, or 'phase1' for every phase 1 dataset")
    p.add_argument("--root", type=Path, default=None, help="data root (default: $STUDIO_DATA or ./data)")
    p.add_argument("--dry-run", action="store_true", help="show what would be downloaded")
    p.add_argument("--allow-large", action="store_true", help="permit downloads over 50 GB (ask first)")
    p.add_argument("--list", action="store_true", help="list known datasets")
    args = p.parse_args(argv)

    if args.list or not args.names:
        for d in registry.DATASETS:
            size = "?" if d.size_gb is None else f"{d.size_gb:g} GB"
            kinds = ",".join(s.kind for s in d.sources)
            print(f"{d.name:20s} {d.role:10s} {size:>8s}  {kinds:8s} {'phase1' if d.phase1 else ''}")
        return 0
    names = [d.name for d in registry.DATASETS if d.phase1] if args.names == ["phase1"] else args.names
    root = args.root or data_root()
    failed = []
    for n in names:
        try:
            download(registry.get(n), root, args.dry_run, args.allow_large)
        except DownloadRefused as e:
            print(f"[{n}] REFUSED: {e}", file=sys.stderr)
            failed.append(n)
        except Exception as e:  # keep going with the other datasets
            print(f"[{n}] FAILED: {type(e).__name__}: {e}", file=sys.stderr)
            failed.append(n)
    if failed:
        print(f"not downloaded: {', '.join(failed)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
