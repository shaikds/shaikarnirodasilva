# Open questions

Ambiguities found while building. Each lists the reading taken so work could continue.

| # | Date | Question | Reading taken for now |
| --- | --- | --- | --- |
| 1 | 2026-12-02 | The brief expects its own GitHub repo with `CLAUDE.md` at the root, but the session's repo (`shaikds/shaikarnirodasilva`) already holds unrelated content. Move to a dedicated repo? | Project lives in `studio-sound/` with its own `CLAUDE.md`, `pyproject.toml` and `docs/`; it can be moved to a new repo as-is (all paths are relative to that folder). |
| 2 | 2026-12-02 | Brief says Python 3.11; the cloud session has 3.13. | `requires-python = ">=3.11"`; tests run on 3.13 here. Pin 3.11 on the cluster if anything breaks. |
| 3 | 2026-12-02 | `download.pytorch.org` is blocked in the cloud session, so the CPU-only torch wheel isn't available. | Installed torch from PyPI (CUDA build, runs on CPU; ~7 GB of disk). Add `download.pytorch.org` to allowed domains for a lighter install. |
