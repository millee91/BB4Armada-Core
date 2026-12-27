# Explicit startup render and final image sizes are required: the live path keeps
# guest post-processing at 1080p even if the host resolution is reduced.
unset LSFGVK_PROFILE LSFG_CONFIG BB_AUTO_RENDER_RES BB_LSFG
export DISABLE_LSFGVK=1 DISABLE_LSFG=1 BB_NATIVE_MAKO=0 BB_FRAME_GEN=0
export BB_LIVE_RES=0 BB_UPSCALER=off BB_UPSCALE_PRESET=0
case "${BB_VELA_RENDER_SIZE:-960x540}" in
    640x480|640x400|960x600|960x540) vela_size="${BB_VELA_RENDER_SIZE:-960x540}" ;;
    *) vela_size=960x540 ;;
esac
export BB_RENDER_RES="$vela_size" BB_OUTPUT_RES="$vela_size"
export BB_VELA_NATIVE_SURFACE=1 BB_WINDOW_SIZE="$vela_size" BB_FULLSCREEN=0 VELA_NPUSR_RES=game
printf 'Vela: fixed scene=%s output=%s; SDL window requested=%s; internal upscaler disabled.\n' "$vela_size" "$vela_size" "$vela_size"
printf '%s\n' 'External Vela integration required; verify the actual Vulkan swapchain size in launch.log.'
