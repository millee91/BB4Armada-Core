#!/usr/bin/env bash
set -euo pipefail
[[ $(uname -m) == aarch64 ]]
# Preserve the pinned image's FlexiBLAS packages during dependency resolution.
dnf install -y --exclude='flexiblas*' --setopt=install_weak_deps=False git python3 findutils tar gzip coreutils gcc gcc-c++ make cmake ninja-build pkgconf-pkg-config binutils zlib-devel vulkan-headers vulkan-loader-devel SDL3-devel  boost-devel fmt-devel magic_enum-devel robin-map-devel xxhash-devel VulkanMemoryAllocator-devel glslang glslang-devel spirv-headers-devel spirv-tools-devel zydis-devel miniz-devel libX11-devel libxcb-devel xorg-x11-proto-devel wayland-devel clang lld protobuf-devel protobuf-compiler json-devel openssl-devel miniupnpc-devel
# Match the full FFmpeg already shipped in Armada, not Fedora's -free variant.
if rpm -q libavcodec >/dev/null 2>&1; then
  ffver=$(rpm -q --qf '%{VERSION}-%{RELEASE}' libavcodec)
  # Armada's own base build uses Negativo17's multimedia repository.
  # Use its matching headers without replacing the device's FFmpeg ABI.
  dnf install -y --exclude='flexiblas*' --setopt=install_weak_deps=False \
    --repofrompath 'negativo-multimedia,https://negativo17.org/repos/multimedia/fedora-$releasever/$basearch/' \
    --setopt=negativo-multimedia.gpgcheck=1 \
    --setopt=negativo-multimedia.gpgkey=https://negativo17.org/repos/RPM-GPG-KEY-slaanesh \
    --setopt=negativo-multimedia.repo_gpgcheck=0 \
    "ffmpeg-devel-$ffver"
  test "$(rpm -q --qf '%{VERSION}-%{RELEASE}' libavcodec)" = "$ffver"
else
  dnf install -y --exclude='flexiblas*' --setopt=install_weak_deps=False libavcodec-free-devel libavformat-free-devel libavutil-free-devel libswresample-free-devel libswscale-free-devel
fi
# Verify the shared-library ABI used by the RP6 after dependency installation.
python3 - <<'PYABI'
import ctypes
expected = {
    "libavformat.so.62": ("avformat_version", 62),
    "libavcodec.so.62": ("avcodec_version", 62),
    "libavutil.so.60": ("avutil_version", 60),
    "libswresample.so.6": ("swresample_version", 6),
    "libswscale.so.9": ("swscale_version", 9),
}
for soname, (symbol, major) in expected.items():
    lib = ctypes.CDLL(soname)
    fn = getattr(lib, symbol)
    fn.restype = ctypes.c_uint
    actual = fn() >> 16
    if actual != major:
        raise SystemExit(f"RP6 ABI mismatch: {soname}: {actual} != {major}")
    print(f"RP6 ABI verified: {soname}")
PYABI
pkg-config --modversion libavcodec libavformat libavutil libswresample libswscale
# Freeze the complete RPM inventory as well as the base image. Repository drift
# must be reviewed before a new build can be published.
rpm -qa --qf '%{NAME}\t%{VERSION}-%{RELEASE}\n' | LC_ALL=C sort > /tmp/actual-rp6-rpms.lock
if ! cmp -s /project/armada/rp6-build-rpms.lock /tmp/actual-rp6-rpms.lock; then
  diff -u /project/armada/rp6-build-rpms.lock /tmp/actual-rp6-rpms.lock | head -100 || true
  echo 'Build RPM inventory differs from the RP6 lock' >&2
  exit 1
fi
echo 'RP6 build RPM inventory verified'
export BB_BUILD_ROOT=/work/build BB_JOBS=2
bash /project/armada/build-armada.sh
dist=/work/build/kitocato/dist/bloodborne-linux-arm64
test -x "$dist/app/bin/bb-probe"
test -s "$dist/app/bin/gpu/libbbnet20.so"
readelf -h "$dist/app/bin/bb-probe" | grep AArch64 >/dev/null
test -x "$dist/play-vela.sh"
test -x "$dist/play-thd.sh"
test -s "$dist/lib/libbbmako.so"
test -s "$dist/lsfg-linux/liblsfg-vk.so"
if [ -f /work/image-digest.txt ]; then cp /work/image-digest.txt "$dist/armada-image.txt"; fi
if [[ -n ${BB_UPSTREAM_SHA:-} ]]; then
  python3 - "$dist/upstream-release.json" <<'PYUPSTREAM'
import json, os, re, sys
tag, sha = os.environ["BB_UPSTREAM_TAG"], os.environ["BB_UPSTREAM_SHA"]
if not re.fullmatch(r"android-\d+\.\d+\.\d+", tag) or not re.fullmatch(r"[a-f0-9]{40}", sha):
    raise SystemExit("Invalid upstream release identity")
with open(sys.argv[1], "w") as out:
    json.dump({"tag": tag, "sha": sha}, out)
    out.write("\n")
PYUPSTREAM
fi
printf '%s\n' "${BB_RELEASE_TAG:?Missing release tag}" > "$dist/release-tag.txt"
test -x "$dist/updater.py"
# Build artifacts cannot carry user data, game executables or game-derived AOT.
for dir in game aot data; do
    test -d "$dist/$dir"
    if find "$dist/$dir" -mindepth 1 -print -quit | grep -q .; then
        echo "Unexpected persistent files in package: $dir" >&2
        exit 1
    fi
done
if find "$dist" -type f \( -iname 'eboot.bin' -o -iname 'libbbaot.so' -o -iname '*.pkg' -o -iname '*.self' -o -iname '*.sprx' -o -iname 'license.info' \) -print -quit | grep -q .; then
    echo 'Unexpected game data in package' >&2
    exit 1
fi
tar -C "$(dirname "$dist")" -czf /work/result/bloodborne-linux-arm64.tar.gz "$(basename "$dist")"
# Verify the actual packaged runtime with the same archive validator used on the RP6.
python3 - "$dist/updater.py" /work/result/bloodborne-linux-arm64.tar.gz "$BB_RELEASE_TAG" <<'PY'
import importlib.util, sys, tempfile
from pathlib import Path
src, archive, tag = sys.argv[1:]
spec = importlib.util.spec_from_file_location("updater", src)
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)
if not updater.version(tag):
    raise SystemExit("Release tag does not match the updater format")
with tempfile.TemporaryDirectory(dir="/work") as tmp:
    updater.extract_runtime(Path(archive), Path(tmp), tag)
print("Release archive passed the on-device updater validator")
PY
mkdir -p /work/source/orchestration
cp -a /project/armada /project/LICENSE /project/README.md /work/source/orchestration/
tar --exclude=.git --exclude=out --exclude=dist --exclude=build --exclude=pgo -czf /work/result/corresponding-source.tar.gz -C /work source -C /work/build src kitocato
cd /work/result
sha256sum bloodborne-linux-arm64.tar.gz corresponding-source.tar.gz >SHA256SUMS
