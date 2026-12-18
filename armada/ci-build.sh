#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Compile open-source runtime tooling only. No game files or releases.
set -euo pipefail
repo=$(cd -- "$(dirname -- "$0")/.." && pwd)
[[ $(uname -m) == aarch64 ]] || { echo 'Native ARM64 runner required' >&2; exit 1; }
output=$(realpath -m "${1:-$repo/out/armada-test}")
mkdir -p "$output"
work=$(mktemp -d "${RUNNER_TEMP:-/tmp}/bb4armada.XXXXXXXX")
trap 'sudo rm -rf -- "$work"' EXIT
mkdir "$work/result" "$work/build"
# Copy clean sources, including submodules, to the isolated build tree.
# The shared cache must never contain patched code or compiler output.
source_cache=${BB_SOURCE_CACHE:-$work/source-cache}
bash "$repo/armada/fetch-sources.sh" "$source_cache"
cp -a "$source_cache/src" "$source_cache/kitocato" "$work/build/"
# Podman runs as root; give the isolated copies matching Git ownership.
sudo chown -R 0:0 "$work/build"
image=ghcr.io/armada-os/armada:testing
tag="bloodborne-armada-$(date -u +%Y%m%d)-${GITHUB_RUN_ID:-0}"
if [[ ${GITHUB_RUN_ATTEMPT:-1} != 1 ]]; then tag="$tag-a$GITHUB_RUN_ATTEMPT"; fi
export PYTHONDONTWRITEBYTECODE=1
python3 "$repo/armada/test-updater.py"
if ! command -v podman >/dev/null; then
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends podman
fi
status=0
(
  sudo podman pull --arch arm64 "docker://$image" || exit $?
  digest=$(sudo podman image inspect "$image" --format '{{.Digest}}') || exit $?
  [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || exit 1
  pinned="${image%:*}@$digest"
  printf '%s\n' "$pinned" > "$work/image-digest.txt" || exit $?
  source_sha=$(git -C "$repo" rev-parse HEAD) || exit $?
  sudo podman run --rm --pull=never --arch arm64 --user 0:0 --entrypoint /bin/bash \
      -e BB_RELEASE_TAG="$tag" -e BB4ARMADA_SOURCE_SHA="$source_sha" \
      -v "$repo:/project:ro" -v "$work:/work" "$pinned" /project/armada/ci-container.sh
) > "$output/build.log" 2>&1 || status=$?
sudo chown -R "$(id -u):$(id -g)" "$work"
if [[ "$status" != 0 ]]; then
    tail -100 "$output/build.log" >&2
    exit "$status"
fi
(cd "$work/result" && sha256sum -c SHA256SUMS)
cp "$work/result/"* "$output/"
printf '%s\n' "Candidate artifacts: $output"
