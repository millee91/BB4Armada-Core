#!/usr/bin/env bash
# Build the native runtime against the Armada OS userspace. No game files.
set -euo pipefail
[[ $(uname -m) == aarch64 ]] || { echo 'Native aarch64 required'; exit 1; }
HERE=$(cd -- "$(dirname -- "$0")" && pwd)
source "$HERE/git-retry.sh"
ROOT=${BB_BUILD_ROOT:-$HOME/bb-armada-build}
export BB_JOBS=${BB_JOBS:-2}
export BB_TUNE_FLAGS=""
export BB_PGO=off
export BB_LTO=OFF
SRC="$ROOT/src"
KIT="$ROOT/kitocato"
FORK="$SRC/Bloodborne-Android"
DIST="$KIT/dist/bloodborne-linux-arm64"
mkdir -p "$SRC"
git_clone_retry --quiet --single-branch --branch v0.4 https://github.com/kitocato/bloodborne-linux-arm64.git "$KIT"
# Build the pinned upstream baseline from our public fork; orchestration is
# taken from the checked-out BB4Armada source revision.
git_clone_retry --quiet --no-checkout https://github.com/millee91/BB4Armada-Core.git "$FORK"
git -C "$FORK" checkout --quiet --detach d9750900a6472eedc511748e1e640a8798533075
test "$(git -C "$FORK" rev-parse HEAD)" = "d9750900a6472eedc511748e1e640a8798533075"
git_retry -C "$FORK" submodule update --init --recursive
git_clone_retry --quiet --depth 1 --branch v1.4.363 https://github.com/KhronosGroup/Vulkan-Headers.git "$SRC/Vulkan-Headers"
git_clone_retry --quiet --depth 1 --branch v0.9.7 https://github.com/Neargye/magic_enum.git "$SRC/magic_enum"
bash "$HERE/linux-fg/build.sh" --fetch-only "$ROOT" "$DIST"
python3 "$HERE/patch-upstream.py" "$FORK"
python3 "$HERE/linux-fg/patch-renderer.py" "$FORK"
export CMAKE_PREFIX_PATH="$KIT/shims/cmake"
export CFLAGS="$BB_TUNE_FLAGS"
export CXXFLAGS="$BB_TUNE_FLAGS -I$SRC/Vulkan-Headers/include -I$SRC/magic_enum/include -I$HERE/linux-fg"
# Check the flags on the actual compiler before the full build.
printf 'int main(void){return 0;}\n' | gcc $BB_TUNE_FLAGS -x c - -o "$ROOT/compiler-test"
printf 'Build source: %s\n' "$(git -C "$FORK" rev-parse HEAD)"
printf 'Reference build: upstream -O2, generic ARM64, LTO/PGO off\n'
if ! (cd "$FORK"; bash build.sh) ; then
  for f in "$FORK/out/gpu-build.log" "$FORK/out/cpu-build.log"; do
    [[ ! -f "$f" ]] || tail -150 "$f"
  done
  exit 1
fi
mkdir -p "$DIST"/{app/bin/gpu,app/bin/cpu,app/logs,lib,aot,data,game}
bash "$HERE/linux-fg/build.sh" "$ROOT" "$DIST"
cp "$FORK/run.sh" "$DIST/app/"
cp -r "$FORK/scripts" "$FORK/patches" "$DIST/app/"
install -m755 "$FORK/out/bb-probe" "$FORK/out/bb-gpu-capabilities" "$DIST/app/bin/"
install -m755 "$FORK/out/gpu/libbbgpu.so" "$FORK/out/gpu/libbbnet20.so" "$DIST/app/bin/gpu/"
install -m755 "$FORK/out/cpu/libbbcpu.so" "$DIST/app/bin/cpu/"
readelf -h "$DIST/app/bin/gpu/libbbnet20.so" | grep AArch64 >/dev/null
readelf --dyn-syms --wide "$DIST/app/bin/gpu/libbbnet20.so" | grep -E 'GLOBAL.*bbnet_init$' >/dev/null
# Keep the host Vulkan loader, driver, SDL, glibc and libstdc++ rather than
# overriding Armada's graphics stack with a different Fedora userspace.
# Copy only non-core dependencies that might not be installed on a retail image.
for f in "$DIST/app/bin/bb-probe" "$DIST/app/bin/gpu/libbbgpu.so" "$DIST/app/bin/gpu/libbbnet20.so" "$DIST/app/bin/cpu/libbbcpu.so"; do
  LD_LIBRARY_PATH="$DIST/app/bin/gpu:$DIST/app/bin/cpu" ldd "$f" >> "$DIST/runtime-dependencies.txt"
done
if grep -q 'not found' "$DIST/runtime-dependencies.txt"; then cat "$DIST/runtime-dependencies.txt"; exit 1; fi
while read -r soname path; do
  case "$soname" in
    libminiz*|libZydis*|libZycore*|libprotobuf*|libabsl*|libutf8*|libminiupnpc*|libre2*|libfmt*|libboost*)
      cp -L "$path" "$DIST/lib/$soname";;
  esac
done < <(awk '$2 == "=>" && substr($3,1,1)=="/" {print $1, $3}' "$DIST/runtime-dependencies.txt" | sort -u)
# Record provenance for redistributed host libraries and include their
# installed license files. Source RPM names allow subsequent release review.
mkdir -p "$DIST/licenses/rpm"
while read -r soname path; do
  [[ -f "$DIST/lib/$soname" ]] || continue
  rpm -qf --qf "%{NAME} %{VERSION}-%{RELEASE} %{SOURCERPM} %{LICENSE}\n" "$path" >> "$DIST/licenses/rpm-components.txt"
  pkg=$(rpm -qf --qf '%{NAME}' "$path")
  mkdir -p "$DIST/licenses/rpm/$pkg"
  while IFS= read -r license; do
    [[ -f "$license" ]] || continue
    cp -L "$license" "$DIST/licenses/rpm/$pkg/"
  done < <(rpm -qL "$pkg")
done < <(awk '$2 == "=>" && substr($3,1,1)=="/" {print $1, $3}' "$DIST/runtime-dependencies.txt" | sort -u)
gcc -O2 -fPIC -shared -fno-builtin -Wl,-soname,libm.so \
  -Wl,--version-script="$KIT/shims/bionic-libm/bionic_libm.map" "$KIT/shims/bionic-libm/bionic_libm.c" -o "$DIST/lib/libm.so"
install -m755 "$HERE/launch-native.sh" "$DIST/bloodborne.sh"
install -m755 "$HERE/thd.py" "$DIST/thd.py"
install -m755 "$HERE/updater.py" "$DIST/updater.py"
install -m755 "$HERE/play-thd.sh" "$DIST/play-thd.sh"
install -m755 "$HERE/play-vela.sh" "$HERE/vela-profile.sh" "$DIST/"
for f in "$DIST/app/bin/bb-probe" "$DIST/app/bin/bb-gpu-capabilities" "$DIST"/app/bin/{cpu,gpu}/*.so; do
  strip --strip-debug "$f"
done
cp "$FORK/LICENSE" "$DIST/LICENSE"
mkdir -p "$DIST/licenses"
cp "$HERE/licenses/GPL-3.0.txt" "$DIST/licenses/"
cp "$FORK/tools/android/frontend/THIRD_PARTY_LICENSES.txt" "$DIST/licenses/THIRD_PARTY_LICENSES.txt"
cp "$HERE/README.md" "$DIST/README-BB4Armada.md"
cp "$FORK/README.md" "$DIST/README-upstream.md"
cp "$KIT/THIRD_PARTY.md" "$DIST/THIRD_PARTY-shims.md"
# Preserve notices of compiled-in dependencies (including submodules, shaders,
# fonts and frame-generation code), not only the shared objects copied above.
python3 "$HERE/collect-notices.py" "$DIST/licenses/source-trees" \
    "core=$FORK" "bloodframe=$SRC/bloodframe" "shims=$KIT" \
    "vulkan_headers=$SRC/Vulkan-Headers" "magic_enum=$SRC/magic_enum"
# Build-time/header-only packages can contribute code to the runtime as well.
# Keep the exact source RPM and declared license for review.
rpm -qa --qf '%{NAME}\t%{VERSION}-%{RELEASE}\t%{SOURCERPM}\t%{LICENSE}\n' | sort \
    > "$DIST/licenses/build-environment-rpms.tsv"
for pkg in boost-devel fmt-devel robin-map-devel VulkanMemoryAllocator-devel \
    xxhash-devel zydis-devel miniz-devel json-devel openssl-devel protobuf-devel \
    miniupnpc-devel vulkan-headers SDL3-devel spirv-headers-devel spirv-tools-devel; do
    rpm -q "$pkg" >/dev/null 2>&1 || continue
    mkdir -p "$DIST/licenses/rpm/$pkg"
    while IFS= read -r license; do
        [[ -f "$license" ]] || continue
        cp -L "$license" "$DIST/licenses/rpm/$pkg/"
    done < <(rpm -qL "$pkg")
done
{
  cat /etc/os-release
  gcc --version | head -n1
  printf '%s\n' "Reference: upstream -O2 generic ARM64 BB_LTO=$BB_LTO BB_PGO=$BB_PGO"
  printf 'Source commit: %s\n' "$(git -C "$FORK" rev-parse HEAD)"
  printf 'BB4Armada source commit: %s\n' "${BB4ARMADA_SOURCE_SHA:-unknown}"
  rpm -q glibc libstdc++ mesa-vulkan-drivers vulkan-loader SDL3 || true
} > "$DIST/build-environment.txt"
printf 'Runtime built: %s\n' "$DIST"
