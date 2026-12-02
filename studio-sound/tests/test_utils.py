import random

import numpy as np
import torch

from studio_sound.utils import data_root, get_device, rng, seed_everything


def _draw():
    return random.random(), float(np.random.rand()), float(torch.rand(1))


def test_seed_everything_is_reproducible():
    seed_everything(42)
    a = _draw()
    seed_everything(42)
    assert _draw() == a
    seed_everything(43)
    assert _draw() != a


def test_rng_is_independent_and_seeded():
    assert rng(1).random() == rng(1).random()
    assert rng(1).random() != rng(2).random()


def test_device():
    assert get_device("cpu").type == "cpu"
    assert get_device().type == ("cuda" if torch.cuda.is_available() else "cpu")


def test_data_root(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    assert data_root() == tmp_path
    monkeypatch.delenv("STUDIO_DATA")
    assert str(data_root("fallback")) == "fallback"


def test_package_layout():
    import studio_sound.data, studio_sound.eval, studio_sound.models, studio_sound.sim, studio_sound.train  # noqa
