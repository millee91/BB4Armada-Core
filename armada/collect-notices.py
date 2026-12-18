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
import os

def collect(source, target):
    records = []
    excluded = {".git", "build", "out", "dist", "__pycache__", "target"}
    for directory, dirs, names in os.walk(source, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in excluded)
        for filename in sorted(names):
            path = pathlib.Path(directory) / filename
            rel = path.relative_to(source)
            name = path.name.upper()
            if path.is_symlink() or not path.is_file() or not (
                name.startswith(("LICENSE", "LICENCE", "COPYING", "COPYRIGHT", "NOTICE", "LEGAL", "AUTHORS"))
                or any(p.upper() == "LICENSES" for p in rel.parts[:-1])
            ):
                continue
            if path.suffix.lower() in {".exe", ".dll", ".so", ".a", ".o", ".asm", ".bin", ".png", ".jpg"}:
                continue
            if path.stat().st_size > 16 * 1024 * 1024:
                raise SystemExit(f"Unexpectedly large license candidate: {path}")
            data = path.read_bytes()
            # Test fixtures occasionally have names like copyright.exe.
            # Never include binary data in a license notice archive.
            if b"\x00" in data or data.startswith((b"MZ", b"\x7fELF")):
                continue
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            records.append({"file": str(rel), "sha256": hashlib.sha256(data).hexdigest()})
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
