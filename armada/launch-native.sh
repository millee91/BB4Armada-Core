#!/usr/bin/env bash
# Native glibc launch of the upstream Android project's Linux build (no APK).
set -e
B=$(cd -- "$(dirname -- "$(readlink -f "$0")")" && pwd)
# Folder releases check for updates before loading game libraries. Keep the Steam target stable.
if [ "${BB_UPDATE_DISPATCHED:-0}" != 1 ] && [ -z "${APPIMAGE:-}" ] && [ -f "$B/updater.py" ]; then
    exec python3 "$B/updater.py" "$@"
fi
exec >>"$B/launch.log" 2>&1
printf '\n=== %s | upstream android-2.4.2 native Linux ===\n' "$(date)"
export PATH=/usr/bin:$PATH
export BB_VELA_INHERITED_LIBS="${BB_VELA_INHERITED_LIBS-${LD_LIBRARY_PATH:-}}"
export LD_LIBRARY_PATH="$B/lib:$B/app/bin/gpu:$B/app/bin/cpu"
export BB_PREBUILT=1
export BB_DATA_DIR="${BB_DATA_DIR:-$B/data}"
export BB_GAME_DIR="${BB_GAME_DIR:-$B/game}"
export BB_AOT="${BB_AOT:-$B/aot/libbbaot.so}"
export BB_FPS_DEFAULT=60
export BB_LIVE_RES=1
export BB_STALL_DUMP="${BB_STALL_DUMP:-30}"
# Persistent, user-editable diagnostics for all cached AppImage versions.
[ ! -f "$BB_DATA_DIR/tune.env" ] || . "$BB_DATA_DIR/tune.env"
[ ! -f "$B/tune.env" ] || . "$B/tune.env"
# Online is the default; explicit offline preference is persistent via tune.env.
export BB_THD_HELPER="$B/thd.py"
if [ -z "${BB_ONLINE+x}" ]; then
    modefile="${XDG_CONFIG_HOME:-$HOME/.config}/bb-armada/online-mode"
    if [ -f "$modefile" ]; then
        saved_online=""
        read -r saved_online < "$modefile" || true
        case "$saved_online" in
            0|1) export BB_ONLINE="$saved_online" ;;
            *) echo "Invalid online-mode preference; using default." ;;
        esac
    fi
fi
export BB_VELA_MODE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/bb-armada/vela-mode"
if [ -z "${BB_FG_MODE+x}" ] && [ -f "$BB_VELA_MODE_FILE" ]; then
    read -r saved_vela < "$BB_VELA_MODE_FILE" || true
    if [ "$saved_vela" = 1 ]; then export BB_FG_MODE=vela; fi
fi
export BB_ASPECT_MODE_FILE="${XDG_CONFIG_HOME:-$HOME/.config}/bb-armada/aspect-mode"
if [ -z "${BB_ASPECT_MODE+x}" ] && [ -f "$BB_ASPECT_MODE_FILE" ]; then
    read -r BB_ASPECT_MODE < "$BB_ASPECT_MODE_FILE" || true
fi
original_args=("$@")
args=()
if [ "${BB_VELA_PROFILE:-0}" = 1 ]; then
    export BB_FG_MODE="${BB_FG_MODE:-vela}"
fi
for arg in "$@"; do
    case "$arg" in
      --offline) export BB_ONLINE=0 ;;
      --online) export BB_ONLINE=1 ;;
      --vela) export BB_FG_MODE=vela ;;
      --aspect=auto|--aspect=16:9|--aspect=16:10|--aspect=4:3) export BB_ASPECT_MODE="${arg#--aspect=}" ;;
      --rp6-performance) export BB_RP6_PERFORMANCE=1 ;;
      --native) export BB_FG_MODE=off ;;
      --mako) export BB_FG_MODE=mako ;;
      --lsfg) export BB_FG_MODE=lsfg ;;
      --fsr-fg) export BB_FG_MODE=fsr ;;
      *) args+=("$arg") ;;
    esac
done
set -- "${args[@]}"
if [ "${BB_FG_MODE:-off}" = vela ]; then
    export BB_VELA_PROFILE=1
    export LD_LIBRARY_PATH="$LD_LIBRARY_PATH${BB_VELA_INHERITED_LIBS:+:$BB_VELA_INHERITED_LIBS}"
fi
if [ "${BB_ONLINE:-1}" = 0 ]; then
    export BB_ONLINE=0
    unset BB_THD_TOKEN BB_THD_ONLINE_ID BB_THD_AUTH BB_THD_SERVER BB_NET_BACKEND BB_NET_MODULE SHADPS4_HTTP_HOST_OVERRIDES_JSON
    unset BB_SHADNET_NPID BB_SHADNET_PASSWORD BB_SHADNET_TOKEN BB_SHADNET_SERVER BB_SHADNET_WEBAPI BB_COMMUNITY_SERVER BB_CLIENT_VERSION
elif [ "${BB_THD_LAUNCHED:-0}" != 1 ]; then
    # The helper chooses the account for the selected backend; it preserves
    # the existing first-launch THD behavior and handles SuperMedo login.
    exec python3 "$B/thd.py" play "${original_args[@]}"
fi
# Opt-in low GPU load profile; preserve the normal settings file.
if [ "${BB_RP6_PERFORMANCE:-0}" = 1 ]; then
    mkdir -p "$BB_DATA_DIR"
    export BB_CONFIG="$BB_DATA_DIR/bbport-rp6.ini"
    if [ ! -f "$BB_CONFIG" ]; then
        cat > "$BB_CONFIG" <<'EOF'
menu_language=en
output_res=960x540
upscaler=off
preset=0
live_resolution=1
model_lod=1
effect_chromatic_aberration=0
effect_dof=0
effect_motion_blur=0
effect_ssao=0
effect_game_aa=0
effect_dynamic_shadows=0
effect_ssr=0
show_fps=1
EOF
    fi
    export BB_LIVE_RES=1
    echo "RP6 performance profile: $BB_CONFIG"
fi
# Resolve the saved aspect once per launch, before patches and Vulkan start.
. "$B/display-profile.sh"
export BB_ASPECT_ACTIVE=$(bb_choose_aspect "${BB_ASPECT_MODE:-auto}")
read -r vela_render aspect_output < <(bb_profile_sizes "$BB_ASPECT_ACTIVE")
export BB_VELA_RENDER_SIZE="$vela_render"
if [ "$BB_ASPECT_ACTIVE" != 16:9 ] && [ "${BB_FG_MODE:-off}" != vela ] && [ -z "${BB_RENDER_RES:-}" ]; then
    export BB_ASPECT_OUTPUT="$aspect_output"
    export BB_WINDOW_SIZE="${BB_WINDOW_SIZE:-$aspect_output}"
    export BB_FULLSCREEN="${BB_FULLSCREEN:-0}"
else
    unset BB_ASPECT_OUTPUT
fi
printf 'Display profile: %s (%s)\n' "$BB_ASPECT_ACTIVE" "${BB_ASPECT_MODE:-auto}"
# Exactly one interpolation implementation at a time.
case "${BB_FG_MODE:-off}" in
  mako)
    export BB_NATIVE_MAKO=1 BB_FRAME_GEN=0 DISABLE_LSFG=1 DISABLE_LSFGVK=1
    export BB_MAKO_MODEL_DIR="${BB_MAKO_MODEL_DIR:-$BB_DATA_DIR/mako-fg/model}"
    unset BB_LSFG
    ;;
  lsfg)
    export BB_NATIVE_MAKO=0 BB_FRAME_GEN=0 DISABLE_LSFGVK=1
    if [ -f "${LSFG_DLL_PATH:-}" ] && [ -f "$B/lsfg-linux/liblsfg-vk.so" ]; then
        unset DISABLE_LSFG
        export VK_ADD_LAYER_PATH="$B/lsfg-linux${VK_ADD_LAYER_PATH:+:$VK_ADD_LAYER_PATH}"
        export VK_INSTANCE_LAYERS="VK_LAYER_LS_frame_generation${VK_INSTANCE_LAYERS:+:$VK_INSTANCE_LAYERS}"
        export LSFG_LEGACY=1 LSFG_MULTIPLIER=2 LSFG_FLOW_SCALE=0.75 LSFG_PERFORMANCE_MODE=1
        export LSFG_EXPERIMENTAL_PRESENT_MODE=immediate BB_LSFG=1
    else
        export DISABLE_LSFG=1
        unset BB_LSFG
        echo 'Native LSFG unavailable: select your own Lossless.dll; continuing without FG.'
    fi
    ;;
  fsr)
    export BB_NATIVE_MAKO=0 BB_FRAME_GEN=1 DISABLE_LSFG=1 DISABLE_LSFGVK=1
    unset BB_LSFG
    ;;
  vela)
    export BB_NATIVE_MAKO=0 BB_FRAME_GEN=0 BB_VELA_PROFILE=1
    . "$B/vela-profile.sh"
    ;;
  *)
    export BB_NATIVE_MAKO=0 BB_FRAME_GEN=0 DISABLE_LSFG=1 DISABLE_LSFGVK=1
    unset BB_LSFG
    ;;
esac
printf 'Selected frame generation: %s\n' "${BB_FG_MODE:-off}"
printf 'Stall diagnostic: %s seconds; audio: %s; Vela profile: %s\n' "$BB_STALL_DUMP" "${BB_AUDIO:-default}" "${BB_VELA_PROFILE:-0}"
test -f "$BB_AOT"
cd "$B/app"
exec bash run.sh "$@"


