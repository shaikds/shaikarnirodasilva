"""Regenerate docs/LICENSES.md from studio_sound/data/registry.py.

    python scripts/make_licenses.py          # write
    python scripts/make_licenses.py --check  # exit 1 if out of date
"""

import argparse
import sys
from pathlib import Path

from studio_sound.data.registry import DATASETS, WEIGHTS_PUBLICATION_FLAG

OUT = Path(__file__).resolve().parents[1] / "docs" / "LICENSES.md"
ROLE_ORDER = ["clean", "noise", "rir", "mic_ir", "test", "checkpoint", "tool"]
ROLE_TITLE = {"clean": "Clean targets", "noise": "Noise", "rir": "Room impulse responses",
              "mic_ir": "Microphone / device IRs", "test": "Real-world test sets (never used for training)",
              "checkpoint": "Pretrained checkpoints", "tool": "Evaluation tools"}


def cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def render() -> str:
    lines = [
        "# Licenses",
        "",
        "Generated from `studio_sound/data/registry.py` by `python scripts/make_licenses.py`; edit the registry, "
        "not this file. Confidence \"high\" = well-known license, consistent across sources; \"verify\" = sources "
        "conflict or were not reachable from the cloud session. Nothing here was read off the dataset pages "
        "themselves (those hosts are blocked in the cloud session): confirm every row on the cluster before release.",
        "",
        "The project release is research / non-commercial (CLAUDE.md). Every non-commercial (NC) and share-alike "
        "(SA) term below applies to anything derived from that item.",
        "",
        "## Decision needed",
        "",
        WEIGHTS_PUBLICATION_FLAG,
        "",
    ]
    for role in ROLE_ORDER:
        rows = [d for d in DATASETS if d.role == role]
        if not rows:
            continue
        lines += [f"## {ROLE_TITLE[role]}", "",
                  "| Name | License | Link | Phase 1 | Confidence | Notes |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for d in rows:
            lines.append(f"| {cell(d.title)} (`{d.name}`) | {cell(d.license)} | [link]({d.link}) | "
                         f"{'yes' if d.phase1 else 'later'} | {'high' if d.verified else 'verify'} | {cell(d.notes)} |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    text = render()
    if args.check:
        ok = OUT.exists() and OUT.read_text() == text
        print("LICENSES.md is up to date" if ok else "LICENSES.md is out of date: run scripts/make_licenses.py")
        return 0 if ok else 1
    OUT.write_text(text)
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
