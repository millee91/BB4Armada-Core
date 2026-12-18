#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Collect original license/notice files from actual dependency source trees.
This is evidence collection, not a license compatibility determination.
"""
import hashlib
import pathlib
import shutil
import sys
import json

def collect(source, target):
    records = []
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if any(part in {".git", "build", "out", "dist", "__pycache__", "target"} for part in rel.parts):
            continue
        name = path.name.upper()
        if path.is_symlink() or not path.is_file() or not name.startswith(
            ("LICENSE", "LICENCE", "COPYING", "COPYRIGHT", "NOTICE", "LEGAL", "AUTHORS")
        ):
            continue
        if path.stat().st_size > 16 * 1024 * 1024:
            raise SystemExit(f"Unexpectedly large license candidate: {path}")
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        records.append({"file": str(rel), "sha256": hashlib.sha256(dest.read_bytes()).hexdigest()})
    return records

def main():
    target = pathlib.Path(sys.argv[1])
    target.mkdir(parents=True, exist_ok=True)
    inventory = {}
    for arg in sys.argv[2:]:
        label, source = arg.split("=", 1)
        if not label.isidentifier() or label in inventory:
            raise SystemExit(f"Invalid or duplicate label: {label}")
        root = pathlib.Path(source)
        if not root.is_dir():
            raise SystemExit(f"Missing dependency tree: {root}")
        inventory[label] = collect(root, target / label)
        if not inventory[label]:
            raise SystemExit(f"No license/notice candidates found: {label}")
    (target / "inventory.json").write_text(json.dumps(inventory, indent=2) + "\n")

if __name__ == "__main__":
    main()
