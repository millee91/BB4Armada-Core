# Explicit startup render and final image sizes are required: the live path keeps
# guest post-processing at 1080p even if the host resolution is reduced.
unset LSFGVK_PROFILE LSFG_CONFIG BB_AUTO_RENDER_RES BB_LSFG
export DISABLE_LSFGVK=1 DISABLE_LSFG=1 BB_NATIVE_MAKO=0 BB_FRAME_GEN=0
export BB_FPS=30 BB_LIVE_RES=0 BB_UPSCALER=off BB_UPSCALE_PRESET=0
export BB_RENDER_RES=960x540 BB_OUTPUT_RES=960x540
export BB_VELA_NATIVE_SURFACE=1 BB_WINDOW_SIZE=960x540 BB_FULLSCREEN=0 VELA_NPUSR_RES=game
printf '%s\n' 'Vela: fixed scene=960x540 output=960x540; SDL window requested=960x540; internal upscaler disabled.'
printf '%s\n' 'External Vela integration required; verify the actual Vulkan swapchain size in launch.log.'
