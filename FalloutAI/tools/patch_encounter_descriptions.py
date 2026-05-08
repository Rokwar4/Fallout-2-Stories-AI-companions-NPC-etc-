# -*- coding: utf-8 -*-
"""Replace Russian encounter descriptions in encounters.json using parallel UTF-8 lines."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FALLOUT_AI = HERE.parent
REPO = FALLOUT_AI.parent

RU_PATH = REPO / "_desc_unique.txt"
EN_PATH = REPO / "_desc_en.txt"
JSON_PATH = FALLOUT_AI / "encounters.json"


def iter_encounter_entries(data: dict):
    """Yield every encounter object from by_table_index and nested by_id lists."""
    for entry in data.get("by_table_index", {}).values():
        yield entry
    for arr in data.get("by_id", {}).values():
        if isinstance(arr, list):
            for entry in arr:
                yield entry


def main() -> None:
    ru_lines = RU_PATH.read_text(encoding="utf-8").splitlines()
    en_lines = EN_PATH.read_text(encoding="utf-8").splitlines()
    if len(ru_lines) != len(en_lines):
        raise SystemExit(
            f"Line count mismatch: RU {len(ru_lines)} vs EN {len(en_lines)}"
        )
    mapping = dict(zip(ru_lines, en_lines))

    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    missing: list[str] = []
    changed = 0
    for entry in iter_encounter_entries(data):
        desc = entry.get("description", "")
        if not desc:
            continue
        if desc in mapping:
            if entry["description"] != mapping[desc]:
                entry["description"] = mapping[desc]
                changed += 1
        elif any("\u0400" <= ch <= "\u04ff" for ch in desc):
            missing.append(desc)
    if missing:
        raise SystemExit(f"Untranslated descriptions ({len(missing)}): {missing[:5]}...")
    JSON_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Patched {changed} encounter description rows.")


if __name__ == "__main__":
    main()
