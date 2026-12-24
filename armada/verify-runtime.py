#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate the shipped archive without installing build dependencies."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import struct
import subprocess
import tarfile


def extract(archive, destination):
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            path = PurePosixPath(member.name)
            if (path.is_absolute() or ".." in path.parts or not path.parts
                    or path.parts[0] != "bloodborne-linux-arm64"
                    or not (member.isdir() or member.isfile())):
                raise SystemExit(f"Unsafe archive entry: {member.name}")
        tar.extractall(destination, filter="data")


def check(root, image, tag, sha):
    if (root / "armada-image.txt").read_text().strip() != image:
        raise SystemExit("Packaged image differs from the pinned image")
    if sha:
        metadata = json.loads((root / "upstream-release.json").read_text())
        if metadata != {"tag": tag, "sha": sha}:
            raise SystemExit("Packaged upstream revision differs from the resolved release")
    required = ("app/bin/bb-probe", "app/bin/bb-gpu-capabilities",
                "app/bin/gpu/libbbgpu.so", "app/bin/gpu/libbbnet20.so",
                "app/bin/cpu/libbbcpu.so", "lib/libbbmako.so",
                "lsfg-linux/liblsfg-vk.so")
    for name in required:
        if not (root / name).is_file():
            raise SystemExit(f"Missing runtime component: {name}")
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C",
           "LD_LIBRARY_PATH": ":".join(str(root / p) for p in
                                       ("lib", "app/bin/gpu", "app/bin/cpu"))}
    failures = []
    count = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            failures.append(f"Unexpected symlink: {path}")
            continue
        if not path.is_file():
            continue
        with path.open("rb") as f:
            header = f.read(20)
        if not header.startswith(bytes((127, 69, 76, 70))):
            if ".so" in path.name and (path.name.endswith(".so") or ".so." in path.name):
                failures.append(f"Non-ELF shared library: {path}")
            continue
        if len(header) < 20 or header[4:6] != bytes((2, 1)):
            failures.append(f"Not a little-endian ELF64: {path}")
            continue
        kind, machine = struct.unpack_from("<HH", header, 16)
        if machine != 183 or kind not in (2, 3):
            failures.append(f"Unexpected ELF architecture/type {machine}/{kind}: {path}")
            continue
        count += 1
        result = subprocess.run(["/usr/bin/ldd", str(path)], env=env,
                                text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=60)
        output = result.stdout
        print(f"=== {path.relative_to(root)} ===\n{output}", flush=True)
        if result.returncode or "not found" in output.lower():
            failures.append(f"Unresolved dependencies: {path.relative_to(root)}")
    if not count:
        failures.append("No ARM64 ELF files were checked")
    if failures:
        raise SystemExit("\n".join(failures))
    print(f"Verified {count} ARM64 ELF files in the packaged runtime")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    unpack = sub.add_parser("extract")
    unpack.add_argument("archive", type=Path)
    unpack.add_argument("destination", type=Path)
    verify = sub.add_parser("check")
    verify.add_argument("root", type=Path)
    verify.add_argument("image")
    verify.add_argument("--tag", default="")
    verify.add_argument("--sha", default="")
    args = parser.parse_args()
    if args.mode == "extract":
        extract(args.archive, args.destination)
    else:
        check(args.root, args.image, args.tag, args.sha)


if __name__ == "__main__":
    main()
