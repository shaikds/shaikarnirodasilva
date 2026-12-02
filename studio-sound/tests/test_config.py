import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from studio_sound.config import apply_overrides, deep_merge, load_config, main

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = sorted((ROOT / "configs" / "experiments").glob("*.yaml"))


def test_deep_merge_is_recursive_and_pure():
    base = {"a": {"x": 1, "y": 2}, "b": 1}
    out = deep_merge(base, {"a": {"y": 3}, "c": 4})
    assert out == {"a": {"x": 1, "y": 3}, "b": 1, "c": 4}
    assert base == {"a": {"x": 1, "y": 2}, "b": 1}


def test_overrides_parse_yaml_values():
    cfg = apply_overrides({"train": {"lr": 1.0}}, ["train.lr=3e-4", "train.steps=7", "new.key=[1, 2]"])
    assert cfg["train"]["steps"] == 7
    assert cfg["new"]["key"] == [1, 2]
    with pytest.raises(ValueError):
        apply_overrides({}, ["no_equals_sign"])


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.stem)
def test_every_experiment_config_resolves(path, monkeypatch):
    monkeypatch.delenv("STUDIO_DATA", raising=False)
    cfg = load_config(path)
    assert "defaults" not in cfg
    assert cfg["name"] == path.stem
    assert "${" not in yaml.safe_dump(cfg)
    assert cfg["paths"]["outputs"] == f"outputs/{path.stem}"


def test_inheritance_and_env(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path))
    cfg = load_config(ROOT / "configs/experiments/smoke.yaml", ["seed=7"])
    assert cfg["paths"]["data_root"] == str(tmp_path)
    assert cfg["seed"] == 7
    assert cfg["train"]["steps"] == 5           # from smoke.yaml
    assert cfg["audio"]["sample_rate"] == 44100  # from base.yaml


def test_typed_reference_and_errors(tmp_path):
    (tmp_path / "a.yaml").write_text("x: 3\ny: ${x}\nz: n${x}\n")
    cfg = load_config(tmp_path / "a.yaml")
    assert cfg["y"] == 3 and cfg["z"] == "n3"
    (tmp_path / "b.yaml").write_text("defaults: [c.yaml]\n")
    (tmp_path / "c.yaml").write_text("defaults: [b.yaml]\n")
    with pytest.raises(ValueError, match="circular"):
        load_config(tmp_path / "b.yaml")
    (tmp_path / "d.yaml").write_text("p: ${env:SURELY_UNSET_VAR_XYZ}\n")
    with pytest.raises(KeyError):
        load_config(tmp_path / "d.yaml")


def test_cli_prints_resolved_config(capsys):
    assert main([str(ROOT / "configs/experiments/smoke.yaml"), "train.steps=9"]) == 0
    cfg = yaml.safe_load(capsys.readouterr().out)
    assert cfg["train"]["steps"] == 9


def test_cli_as_module():
    out = subprocess.run(
        [sys.executable, "-m", "studio_sound.config", "configs/experiments/smoke.yaml"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    assert yaml.safe_load(out)["name"] == "smoke"
