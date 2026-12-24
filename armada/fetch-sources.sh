#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Fetch immutable, clean source trees before the compiler starts.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
source "$here/git-retry.sh"
root=$(realpath -m "${1:?Pass source cache directory}")
mkdir -p "$root/src"
verify_source() {
    local dest="$1" pin="$2" submodules="$3"
    [[ -d "$dest/.git" ]] || return 1
    [[ $(git -C "$dest" rev-parse HEAD) == "$pin" ]] || return 1
    [[ -z $(git -C "$dest" status --porcelain --untracked-files=all) ]] || return 1
    if [[ "$submodules" == yes ]]; then
        local status
        status=$(git -C "$dest" submodule status --recursive) || return 1
        # Rebuild intentionally leaves its nested FEX submodule empty (update=none).
        # The runtime build never uses it. Allow only this known missing gitlink.
        if [[ "$pin" == d9750900a6472eedc511748e1e640a8798533075 ]]; then
            status=$(sed -E '/^-9fbdc00bd6401aff3b32d79e78ff98b8a13e4dcf tools\/recomp\/third_party\/FEX[[:space:]]*$/d' <<< "$status")
        fi
        if grep -Eq '^[-+U]' <<< "$status"; then
            printf 'Unexpected submodule status for %s:\n%s\n' "$dest" "$status" >&2
            return 1
        fi
    fi
}
fetch_source() {
    local url="$1" pin="$2" dest="$3" submodules="$4"
    if [[ -e "$dest" ]]; then
        verify_source "$dest" "$pin" "$submodules" || {
            echo "Invalid cached source: $dest (expected $pin)" >&2
            return 1
        }
        printf 'Cached source: %s %s\n' "$dest" "$pin"
        return
    fi
    local tmp
    tmp=$(mktemp -d)
    if ! (
        set -e
        git init --quiet "$tmp/repo" &&
        git -C "$tmp/repo" remote add origin "$url" &&
        git_retry -C "$tmp/repo" fetch --quiet --depth 1 origin "$pin" &&
        git -C "$tmp/repo" checkout --quiet --detach FETCH_HEAD &&
        [[ $(git -C "$tmp/repo" rev-parse HEAD) == "$pin" ]] &&
        { [[ "$submodules" == no ]] || git_retry -C "$tmp/repo" submodule update --init --recursive --depth 1; } &&
        verify_source "$tmp/repo" "$pin" "$submodules" &&
        mv "$tmp/repo" "$dest"
    ); then
        rm -rf -- "$tmp"
        return 1
    fi
    rmdir "$tmp"
    printf 'Fetched source: %s %s\n' "$dest" "$pin"
}
fetch_source https://github.com/kitocato/bloodborne-linux-arm64.git 936545c803be146fadc5a1439aad316217dfe6f1 "$root/kitocato" no
if [[ -n ${BB_UPSTREAM_SHA:-} ]]; then
    [[ "$BB_UPSTREAM_SHA" =~ ^[a-f0-9]{40}$ ]] || { echo "Invalid upstream commit" >&2; exit 1; }
    fetch_source https://github.com/ducvd89/Bloodborne-Android.git "$BB_UPSTREAM_SHA" "$root/src/Bloodborne-Android" yes
else
    fetch_source https://github.com/millee91/BB4Armada-Core.git d9750900a6472eedc511748e1e640a8798533075 "$root/src/Bloodborne-Android" yes
fi
fetch_source https://github.com/KhronosGroup/Vulkan-Headers.git 6802bb4733b63ed5efd3adb308a6c885ef180ea1 "$root/src/Vulkan-Headers" no
fetch_source https://github.com/Neargye/magic_enum.git e046b69a3736d314fad813e159b1c192eaef92cd "$root/src/magic_enum" no
fetch_source https://github.com/ducvd89/bloodframe.git f4ac713aef58d9403a136e179b3b0d163d85eb66 "$root/src/bloodframe" yes
