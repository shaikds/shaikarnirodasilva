# Open questions

Ambiguities found while building. Each lists the reading taken so work could continue.

| # | Date | Question | Reading taken for now |
| --- | --- | --- | --- |
| 1 | 2026-12-02 | The brief expects its own GitHub repo with `CLAUDE.md` at the root, but the session's repo (`shaikds/shaikarnirodasilva`) already holds unrelated content. Move to a dedicated repo? | Project lives in `studio-sound/` with its own `CLAUDE.md`, `pyproject.toml` and `docs/`; it can be moved to a new repo as-is (all paths are relative to that folder). |
| 2 | 2026-12-02 | Brief says Python 3.11; the cloud session has 3.13. | `requires-python = ">=3.11"`; tests run on 3.13 here. Pin 3.11 on the cluster if anything breaks. |
| 3 | 2026-12-02 | `download.pytorch.org` is blocked in the cloud session, so the CPU-only torch wheel isn't available. | Installed torch from PyPI (CUDA build, runs on CPU; ~7 GB of disk). Add `download.pytorch.org` to allowed domains for a lighter install. |
| 4 | 2026-12-02 | Owner rule: no dataset downloads in cloud sessions, not even samples. Task 2's "done when" (manifests with durations and splits) can therefore only be met on the cluster. | Scripts are tested on local fake data; `scripts/cluster_task2.sh` downloads and builds the manifests on the cluster. `CLAUDE.md` updated with the rule. |
| 5 | 2026-12-02 | Medley-solos-DB has a "female singer" class. v1 excludes vocals, but the brief only says to drop distorted guitar for the reproduction run, and the DSME protocol may include singing. | Keep the singer class for the reproduction run (to match DSME); only distorted electric guitar is excluded. Revisit when the DSME paper's exact split is checked in task 5. |
| 6 | 2026-12-02 | RawStems folder layout not seen yet. Vocals and room mics are dropped by name keywords; distorted electric guitar is probably not marked in file names. | Adapter groups by song and drops by keywords; check the first manifest rows on the cluster. Distorted guitar and noisy/bleeding stems need the quality scorer (planned with task 3, before any training on RawStems). |
| 7 | 2026-12-02 | BS-RoFormer-SW license: the brief says CC BY-NC-SA 4.0, but the original Hugging Face card listed "unknown". | Treat it as CC BY-NC-SA 4.0 (the stricter reading). Confirm on the enerjazzer card on the cluster. |
| 8 | 2026-12-02 | Over 50 GB, so waiting for owner approval: DNS5 noise (58 GB) and RawStems (size unknown, likely over 50 GB). Manual downloads: MicIRP (no direct link found), DNS5 (Microsoft's official script). The WHAM! URL is from memory. | `cluster_task2.sh` only size-checks these and prints the commands to run once approved. |
