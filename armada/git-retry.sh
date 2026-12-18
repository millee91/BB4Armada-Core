#!/usr/bin/env bash
# Retry Git transport errors before failing a candidate build.
git_retry() {
    local attempt
    for attempt in 1 2 3 4 5; do
        if git -c http.version=HTTP/1.1 "$@"; then return 0; fi
        if (( attempt == 5 )); then return 1; fi
        echo "Git operation failed (attempt $attempt/5); retrying in $((attempt * 15))s" >&2
        sleep "$((attempt * 15))"
    done
}

git_clone_retry() {
    local dest="${@: -1}" tmp
    [[ ! -e "$dest" ]] || { echo "Clone destination already exists: $dest" >&2; return 1; }
    tmp=$(mktemp -d "${dest}.clone.XXXXXXXX") || return
    local -a options=("${@:1:$#-1}")
    local attempt
    for attempt in 1 2 3 4 5; do
        if git -c http.version=HTTP/1.1 clone "${options[@]}" "$tmp/repo"; then
            mv -- "$tmp/repo" "$dest"
            rmdir -- "$tmp"
            return 0
        fi
        rm -rf -- "$tmp/repo"
        if (( attempt < 5 )); then
            echo "Git clone failed (attempt $attempt/5); retrying in $((attempt * 15))s" >&2
            sleep "$((attempt * 15))"
        fi
    done
    rmdir -- "$tmp"
    return 1
}
