"""Tiny storage helpers: CSV for eyeballing, SQLite for dedupe and history."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from scraper101 import OUT_DIR


def out_path(name: str) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUT_DIR / name


def write_csv(rows: list[dict], name: str) -> Path:
    p = out_path(name)
    if not rows:
        p.write_text("")
        return p
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return p


def connect(name: str) -> sqlite3.Connection:
    db = sqlite3.connect(out_path(name))
    db.row_factory = sqlite3.Row
    return db
