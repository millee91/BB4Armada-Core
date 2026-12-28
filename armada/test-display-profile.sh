#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source ./display-profile.sh
export BB_DISPLAY_SIZE=1280x960
[[ $(bb_choose_aspect auto) == 4:3 ]]
[[ $(bb_choose_aspect 16:9) == 16:9 ]]
[[ $(bb_choose_aspect 16:10) == 16:10 ]]
[[ $(bb_profile_sizes 4:3) == '640x480 1280x960' ]]
export BB_DISPLAY_SIZE=960x1280
[[ $(bb_choose_aspect auto) == 4:3 ]]
export BB_DISPLAY_SIZE=1920x1080
[[ $(bb_choose_aspect auto) == 16:9 ]]
[[ $(bb_choose_aspect 4:3) == 4:3 ]]
[[ $(bb_choose_aspect 16:10) == 16:10 ]]
[[ $(bb_profile_sizes 16:9) == '960x540 1920x1080' ]]
export BB_DISPLAY_SIZE=1920x1200
[[ $(bb_choose_aspect auto) == 16:10 ]]
[[ $(bb_profile_sizes 16:10) == '960x600 1920x1200' ]]
export BB_DISPLAY_SIZE=1280x800
[[ $(bb_choose_aspect auto) == 16:10 ]]
[[ $(bb_profile_sizes 16:10) == '640x400 1280x800' ]]
for size in 960x540 640x480 960x600 640x400; do
    ( export BB_VELA_RENDER_SIZE="$size"; source ./vela-profile.sh
      [[ "$BB_RENDER_RES" == "$size" && "$BB_OUTPUT_RES" == "$size" && "$BB_WINDOW_SIZE" == "$size" ]]
      [[ "$BB_UPSCALER" == off && "$BB_LIVE_RES" == 0 && "$VELA_NPUSR_RES" == game ]] )
done
echo 'Display/Vela profile tests passed'
