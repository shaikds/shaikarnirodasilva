"""Small shared helpers: seeding, device, data root."""

from __future__ import annotations

import os
import random
from pathlib import Path

import numpy as np
import torch


def seed_everything(seed: int, deterministic: bool = False) -> None:
    """Seed Python, NumPy and PyTorch (CPU and all GPUs).

    ``deterministic=True`` also asks PyTorch for deterministic kernels; slower,
    use it for debugging and tests, not for the big runs.
    """
    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    if deterministic:
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
        torch.use_deterministic_algorithms(True, warn_only=True)
        torch.backends.cudnn.benchmark = False


def rng(seed: int) -> np.random.Generator:
    """An independent NumPy generator; use one per worker / per example."""
    return np.random.default_rng(seed)


def get_device(prefer: str = "auto") -> torch.device:
    """``auto`` → CUDA if available, else CPU. ``cpu`` / ``cuda[:N]`` force one."""
    if prefer == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    return torch.device(prefer)


def data_root(default: str | os.PathLike = "data") -> Path:
    """Dataset root: ``$STUDIO_DATA`` if set, else ``default`` (relative to cwd)."""
    return Path(os.environ.get("STUDIO_DATA", default)).expanduser()


# Separator between the files of a multi-file manifest row (a drum kit). Not "|": RawStems song folders contain it.
MIX_SEP = "\t"
