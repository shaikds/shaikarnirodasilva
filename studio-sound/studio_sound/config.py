"""Experiment configs: one YAML file per experiment, resolved into a plain dict.

Features
- ``defaults: [other.yaml, ...]`` inherits from other files (paths relative to the
  including file), deep-merged in order, then the file's own keys on top.
- ``${env:NAME}`` / ``${env:NAME,fallback}`` reads an environment variable.
- ``${a.b.c}`` refers to another key of the resolved config.
- Command-line overrides ``key.sub=value`` (value parsed as YAML).

Print a resolved config::

    python -m studio_sound.config configs/experiments/smoke.yaml train.steps=5
"""

from __future__ import annotations

import argparse
import copy
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable

import yaml

_REF = re.compile(r"\$\{([^}]+)\}")


def deep_merge(base: dict, override: dict) -> dict:
    """Return a new dict: ``override`` merged into ``base`` recursively."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _load_file(path: Path, _seen: tuple[Path, ...] = ()) -> dict:
    path = path.resolve()
    if path in _seen:
        chain = " -> ".join(str(p) for p in (*_seen, path))
        raise ValueError(f"circular config defaults: {chain}")
    with open(path) as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: top level must be a mapping")
    parents = raw.pop("defaults", []) or []
    if isinstance(parents, str):
        parents = [parents]
    merged: dict = {}
    for parent in parents:
        merged = deep_merge(merged, _load_file(path.parent / parent, (*_seen, path)))
    return deep_merge(merged, raw)


def set_by_path(cfg: dict, dotted: str, value: Any) -> None:
    keys = dotted.split(".")
    node = cfg
    for k in keys[:-1]:
        if not isinstance(node.get(k), dict):
            node[k] = {}
        node = node[k]
    node[keys[-1]] = value


def get_by_path(cfg: dict, dotted: str) -> Any:
    node: Any = cfg
    for k in dotted.split("."):
        if not isinstance(node, dict) or k not in node:
            raise KeyError(dotted)
        node = node[k]
    return node


def apply_overrides(cfg: dict, overrides: Iterable[str]) -> dict:
    cfg = copy.deepcopy(cfg)
    for item in overrides:
        if "=" not in item:
            raise ValueError(f"override must look like key.sub=value, got {item!r}")
        key, raw = item.split("=", 1)
        set_by_path(cfg, key.strip(), yaml.safe_load(raw) if raw != "" else "")
    return cfg


def _resolve_str(s: str, root: dict, depth: int) -> Any:
    if depth > 20:
        raise ValueError(f"interpolation too deep at {s!r}")

    def lookup(expr: str) -> Any:
        expr = expr.strip()
        if expr.startswith("env:"):
            name, sep, fallback = expr[4:].partition(",")
            val = os.environ.get(name.strip())
            if val is None:
                if not sep:
                    raise KeyError(f"environment variable {name.strip()} is not set and has no fallback")
                val = fallback.strip()
            return val
        return _resolve(get_by_path(root, expr), root, depth + 1)

    whole = _REF.fullmatch(s)
    if whole:  # keep the referenced value's type (int, list, ...)
        return lookup(whole.group(1))
    return _REF.sub(lambda m: str(lookup(m.group(1))), s)


def _resolve(node: Any, root: dict, depth: int = 0) -> Any:
    if isinstance(node, dict):
        return {k: _resolve(v, root, depth) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, root, depth) for v in node]
    if isinstance(node, str) and "${" in node:
        return _resolve_str(node, root, depth)
    return node


def load_config(path: str | os.PathLike, overrides: Iterable[str] = ()) -> dict:
    """Load a YAML config with its defaults, apply overrides, resolve references."""
    cfg = _load_file(Path(path))
    cfg = apply_overrides(cfg, overrides)
    cfg = _resolve(cfg, cfg)
    cfg.setdefault("meta", {})["config_path"] = str(Path(path))
    return cfg


def dump_config(cfg: dict) -> str:
    return yaml.safe_dump(cfg, sort_keys=False, default_flow_style=False)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Print a resolved experiment config.")
    p.add_argument("config", help="path to an experiment YAML")
    p.add_argument("overrides", nargs="*", help="key.sub=value overrides")
    args = p.parse_intermixed_args(argv)
    sys.stdout.write(dump_config(load_config(args.config, args.overrides)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
