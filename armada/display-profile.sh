# SPDX-License-Identifier: GPL-2.0-or-later
# Resolve the user preference before the game starts; no compositor assumptions.
bb_display_dimensions() {
    local mode connector
    if [[ ${BB_DISPLAY_SIZE:-} =~ ^[0-9]{3,5}x[0-9]{3,5}$ ]]; then
        printf '%s\n' "$BB_DISPLAY_SIZE"
        return
    fi
    # Prefer the built-in panel; DRM may report portrait dimensions on handhelds.
    for connector in /sys/class/drm/card*-DSI-* /sys/class/drm/card*-eDP-* /sys/class/drm/card*-LVDS-*; do
        [[ -r "$connector/status" && -r "$connector/modes" ]] || continue
        [[ $(<"$connector/status") == connected ]] || continue
        read -r mode < "$connector/modes" || continue
        if [[ $mode =~ ^[0-9]{3,5}x[0-9]{3,5}$ ]]; then printf '%s\n' "$mode"; return; fi
    done
    return 0
}
bb_choose_aspect() {
    local requested="${1:-auto}" mode w h tmp
    case "$requested" in 16:9|4:3|16:10) printf '%s\n' "$requested"; return;; esac
    mode=$(bb_display_dimensions)
    if [[ $mode =~ ^([0-9]{3,5})x([0-9]{3,5})$ ]]; then
        w=$((10#${BASH_REMATCH[1]})); h=$((10#${BASH_REMATCH[2]}))
        if (( w < h )); then tmp=$w; w=$h; h=$tmp; fi
        if (( h > 0 && w * 100 >= h * 125 && w * 100 <= h * 140 )); then echo '4:3'; return; fi
        if (( h > 0 && w * 100 >= h * 155 && w * 100 <= h * 165 )); then echo '16:10'; return; fi
        if (( h > 0 && w * 100 >= h * 170 )); then echo '16:9'; return; fi
    fi
    # Nova device-tree fallback for sessions with no readable panel mode.
    if [[ -r /proc/device-tree/compatible ]] && grep -aq 'retroidpocket,rpnova' /proc/device-tree/compatible; then
        echo '4:3'
    else
        echo '16:9'
    fi
}
bb_profile_sizes() {
    case "$1" in
      4:3) echo '640x480 1280x960';;
      16:10)
        local mode
        mode=$(bb_display_dimensions)
        if [[ $mode == 1280x800 || $mode == 800x1280 ]]; then
            echo '640x400 1280x800'
        else
            echo '960x600 1920x1200'
        fi;;
      *) echo '960x540 1920x1080';;
    esac
}
