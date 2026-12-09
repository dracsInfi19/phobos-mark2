"""Shared JSON knowledge-base loader."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=None)
def load_json(name: str) -> dict:
    path = DATA_DIR / name
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def components() -> list[dict]:
    return load_json("components.json")["components"]


def component_categories() -> list[str]:
    return load_json("components.json")["categories"]


@lru_cache(maxsize=None)
def components_by_id() -> dict:
    return {c["id"]: c for c in components()}
