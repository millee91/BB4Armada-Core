#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Validate the shipped archive without installing build dependencies."""
import argparse
import ast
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


def check_display_profile(root):
    # Test the actual shipped scripts, not just the source checkout. Explicit
    # selections must win over the physical panel's detected aspect.
    subprocess.run(["/bin/bash", "-euc", """
        source "$1"
        export BB_DISPLAY_SIZE=1920x1080
        [[ $(bb_choose_aspect 4:3) == 4:3 ]]
        [[ $(bb_choose_aspect 16:10) == 16:10 ]]
        export BB_DISPLAY_SIZE=1280x960
        [[ $(bb_choose_aspect 16:9) == 16:9 ]]
        [[ $(bb_choose_aspect auto) == 4:3 ]]
        [[ $(bb_profile_sizes 4:3) == '640x480 1280x960' ]]
        """, "display-profile-test", str(root / "display-profile.sh")], check=True)

    # Assert the startup generator uses the catalog's canonical scene bytes,
    # independent of BB_RENDER_RES. The requested size remains in the runtime
    # environment for the native scene-immediate hook slots.
    tree = ast.parse((root / "app/scripts/patches.py").read_text())
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    calls = [n for n in ast.walk(main) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "resolution_writes"]
    if len(calls) != 1 or ast.literal_eval(calls[0].args[1]) != (1280, 720):
        raise SystemExit("Packaged AOT resolution template is not canonical")
    print("Verified packaged aspect selection and AOT resolution template")


def check(root, image, tag, sha):
    check_display_profile(root)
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
