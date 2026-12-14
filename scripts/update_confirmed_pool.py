#!/usr/bin/env python3
"""Fuegt bildbestaetigte Eintraege dem gespeicherten Pool hinzu."""

import json
import os
import sys

from scripts.test_macs import redact, write_pool_files


def update_pool(confirmed_file: str, output_dir: str) -> None:
    with open(confirmed_file, encoding="utf-8") as f:
        confirmed = json.load(f)
    if not isinstance(confirmed, list):
        raise ValueError("Ungueltige Bildtestergebnisse")

    pool_path = os.path.join(output_dir, "pool.json")
    pool = {}
    if os.path.exists(pool_path):
        with open(pool_path, encoding="utf-8") as f:
            for entry in json.load(f):
                pool[(entry["mac"], entry["portal"])] = entry

    for result in confirmed:
        if result.get("working") is not True or result.get("image_confirmed") is not True:
            raise ValueError("Pool-Eintrag ist nicht bildbestaetigt")
        entry = redact(result)
        entry.pop("thumbnail", None)
        pool[(entry["mac"], entry["portal"])] = entry
    write_pool_files(output_dir, list(pool.values()))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Aufruf: python -m scripts.update_confirmed_pool ERGEBNISSE AUSGABEVERZEICHNIS")
    update_pool(sys.argv[1], sys.argv[2])
