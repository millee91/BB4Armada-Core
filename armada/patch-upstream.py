#!/usr/bin/env python3
from pathlib import Path
import sys
p=Path(sys.argv[1])/'build.sh'; s=p.read_text()
old='-DBB_LTO="${BB_LTO:-ON}" -DBB_PGO_DIR="$PWD/pgo"'
new=old+' -DBB_NET=ON -DBB_NET_BBSC=OFF'
if s.count(old)!=1: raise SystemExit('Unexpected upstream build.sh')
s=s.replace(old,new,1)
s=s.replace('-Werror ','-Wno-error ').replace('ninja -C ','ninja -j "${BB_JOBS:-2}" -C ')
p.write_text(s)

cm=Path(sys.argv[1])/'gpu/CMakeLists.txt'; s=cm.read_text()
old='find_package(Protobuf CONFIG QUIET)'
new='''find_package(Protobuf CONFIG QUIET)
    if (NOT Protobuf_FOUND OR NOT TARGET protobuf::protoc)
        find_package(Protobuf MODULE REQUIRED)
    endif()'''
if s.count(old)!=1: raise SystemExit('Unexpected Protobuf configuration')
s=s.replace(old,new,1)
s=s.replace('message(STATUS "Online module: off (missing: ${missing})")','message(FATAL_ERROR "Online module required (missing: ${missing})")')
cm.write_text(s)

# Defensive diagnostic change: initialize the raw VkImageCreateInfo explicitly.
# Prior logs faulted in vkCreateImage, but the cause is not yet proven.
presenter=Path(sys.argv[1])/'gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp'
s=presenter.read_text()
old='''    const vk::ImageCreateInfo image_info = {
        .flags = vk::ImageCreateFlagBits::eMutableFormat,
        .imageType = vk::ImageType::e2D,
        .format = format,
        .extent = {width, height, 1},
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = vk::SampleCountFlagBits::e1,
        .usage = vk::ImageUsageFlagBits::eColorAttachment | vk::ImageUsageFlagBits::eTransferDst |
                 vk::ImageUsageFlagBits::eTransferSrc | vk::ImageUsageFlagBits::eSampled,
    };'''
new='''    const VkImageCreateInfo unsafe_image_info = {
        .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
        .pNext = nullptr,
        .flags = VK_IMAGE_CREATE_MUTABLE_FORMAT_BIT,
        .imageType = VK_IMAGE_TYPE_2D,
        .format = static_cast<VkFormat>(format),
        .extent = {width, height, 1},
        .mipLevels = 1,
        .arrayLayers = 1,
        .samples = VK_SAMPLE_COUNT_1_BIT,
        .tiling = VK_IMAGE_TILING_OPTIMAL,
        .usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT |
                 VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_SAMPLED_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
        .queueFamilyIndexCount = 0,
        .pQueueFamilyIndices = nullptr,
        .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
    };'''
if s.count(old)!=1: raise SystemExit('Unexpected frame image initialization')
s=s.replace(old,new,1)
old='    VkImageCreateInfo unsafe_image_info = static_cast<VkImageCreateInfo>(image_info);\n'
if s.count(old)!=1: raise SystemExit('Unexpected frame image conversion')
s=s.replace(old,'',1)
presenter.write_text(s)

# Add a native 540p output option without renumbering existing settings.
root=Path(sys.argv[1])
def replace_exact(path, old, new):
    p=root/path
    s=p.read_text()
    if s.count(old)!=1: raise SystemExit('Unexpected 540p patch context: '+str(path))
    p.write_text(s.replace(old,new,1))

replace_exact('gpu/shim/bbport_settings.h',
    'OutputWidths[] = {1280, 1920, 2560, 3840}',
    'OutputWidths[] = {1280, 1920, 2560, 3840, 960}')
replace_exact('gpu/shim/bbport_settings.h',
    'OutputHeights[] = {720, 1080, 1440, 2160}',
    'OutputHeights[] = {720, 1080, 1440, 2160, 540}')
replace_exact('gpu/shim/bbport_settings.h', 'OutputCount = 4;', 'OutputCount = 5;')
replace_exact('gpu/shim/bbport_game_menu.cpp',
    'AddText("3840 x 2160", "3840 x 2160")}',
    'AddText("3840 x 2160", "3840 x 2160"), AddText("960 x 540", "960 x 540")}')
replace_exact('gpu/shim/bbport_game_menu.cpp',
    'Final frame: 0-1 1280x720, 2-4 1920x1080, 5-7 2560x1440, 8-10 3840x2160',
    'Final frame: 720p / 1080p / 1440p / 2160p / 540p (live)')

# In Vela mode avoid desktop fullscreen and prevent ordinary SDL resize requests.
# Keep WSI surface capabilities authoritative; never force an invalid Vulkan extent.
replace_exact('gpu/shim/window.cpp',
    'SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_RESIZABLE_BOOLEAN, true);',
    'SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_RESIZABLE_BOOLEAN, !std::getenv("BB_VELA_NATIVE_SURFACE"));')
replace_exact('gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp',
    'fsr_settings.enable = EmulatorSettings.IsFsrEnabled();',
    'fsr_settings.enable = !std::getenv("BB_VELA_NATIVE_SURFACE") && EmulatorSettings.IsFsrEnabled();')
replace_exact('gpu/shadps4/video_core/renderer_vulkan/vk_presenter.cpp',
    'fsr_settings.use_rcas = EmulatorSettings.IsRcasEnabled();',
    'fsr_settings.use_rcas = !std::getenv("BB_VELA_NATIVE_SURFACE") && EmulatorSettings.IsRcasEnabled();')

# ARM64 uses the ImGui overlay, not the x86-only in-game menu. Keep its label
# array in sync and validate indices before accessing it (540p uses index 4).
replace_exact('gpu/shim/bbport_overlay.cpp',
    "\n    static const char* outputs[] = {\"1280 x 720\", \"1920 x 1080\", \"2560 x 1440\", \"3840 x 2160\"};\n",
    "\n    static const char* outputs[] = {\"1280 x 720\", \"1920 x 1080\", \"2560 x 1440\", \"3840 x 2160\", \"960 x 540\"};\n    static_assert(sizeof(outputs) / sizeof(outputs[0]) == BbSettings::OutputCount, \"Output labels must match dimensions\");\n")
replace_exact('gpu/shim/bbport_overlay.cpp',
    "\n            const int output = s.output_res;\n",
    "\n            const int output = std::clamp(s.output_res.load(), 0, BbSettings::OutputCount - 1);\n")
replace_exact('gpu/shim/bbport_overlay.cpp',
    "\n    int output = s.output_res;\n",
    "\n    int output = std::clamp(s.output_res.load(), 0, BbSettings::OutputCount - 1);\n")

# Evaluate ImGui widgets before reading their modified value. The order of C++
# function-argument evaluation is unspecified; on some compilers Store received
# the pre-click value and toggles/sliders appeared stuck.
replace_exact('gpu/shim/bbport_overlay.cpp',
    "    Store(value, v, ImGui::Checkbox(label, &v));",
    "    const bool changed = ImGui::Checkbox(label, &v);\n    Store(value, v, changed);")
replace_exact('gpu/shim/bbport_overlay.cpp',
    "    Store(value, v, ImGui::SliderFloat(label, &v, lo, hi, \"%.2f\"));",
    "    const bool changed = ImGui::SliderFloat(label, &v, lo, hi, \"%.2f\");\n    Store(value, v, changed);")

# Vela's fixed-size startup patch already sets BB_RENDER_RES/BB_OUTPUT_RES.
# Reflect the fixed mode in the overlay and diagnose the actual WSI size without
# overriding a compositor-mandated surface extent.
replace_exact('gpu/shim/bbport_settings.cpp',
    '    v.startup_preset = v.preset;',
    '    if (std::getenv("BB_VELA_NATIVE_SURFACE")) {\n        if (const char* size = std::getenv("BB_OUTPUT_RES")) Set(v, "output_res", size);\n        Set(v, "live_resolution", "0");\n    }\n    v.startup_preset = v.preset;')
replace_exact('gpu/shadps4/video_core/renderer_vulkan/vk_swapchain.cpp',
    '    SetSurfaceProperties();\n    if (extent.width == 0 || extent.height == 0) {',
    '    SetSurfaceProperties();\n    if (std::getenv("BB_VELA_NATIVE_SURFACE")) {\n        std::printf("Vela swapchain: %ux%u (window %ux%u)\\n", extent.width, extent.height, width, height);\n        std::fflush(stdout);\n    }\n    if (extent.width == 0 || extent.height == 0) {')


# Put the server selector directly in the game settings; do not hide it in an account dialog.
replace_exact('gpu/shim/bbport_overlay.cpp', '#include <vector>', '''#include <vector>
#ifndef __ANDROID__
#include <spawn.h>
#include <sys/wait.h>
extern char **environ;
#endif''')
replace_exact('gpu/shim/bbport_overlay.cpp',
    '    ImGui::SeparatorText(BbSettings::MenuText("Temporal upscaler", "Временной апскейлер"));',
    '''#ifndef __ANDROID__
    {
        static pid_t child = 0;
        if (child > 0) {
            int status = 0;
            const pid_t result = waitpid(child, &status, WNOHANG);
            if (result == child || result < 0) child = 0;
        }

        const int selected_server = [] {
            const char* xdg = std::getenv("XDG_CONFIG_HOME");
            const char* home = std::getenv("HOME");
            const std::filesystem::path config =
                xdg && *xdg ? std::filesystem::path(xdg)
                            : (home && *home ? std::filesystem::path(home) / ".config"
                                             : std::filesystem::path(".config"));
            std::ifstream in(config / "bb-armada" / "online-server");
            std::string server;
            return std::getline(in, server) && server == "supermedo" ? 1 : 0;
        }();

        std::string helper;
        if (const char* configured = std::getenv("BB_THD_HELPER"); configured && *configured) {
            helper = configured;
        } else if (const char* root = std::getenv("BB_UPDATE_ROOT"); root && *root) {
            helper = (std::filesystem::path(root) / "thd.py").string();
        } else if (const char* data = std::getenv("BB_DATA_DIR"); data && *data) {
            helper = (std::filesystem::path(data).parent_path() / "thd.py").string();
        } else {
            helper = "../thd.py";
        }

        const bool helper_ready = std::filesystem::is_regular_file(helper);
        ImGui::SeparatorText("Online server");
        ImGui::TextWrapped("Choose the server used at the next game start. SuperMedo is experimental.");
        if (!helper_ready) {
            ImGui::TextWrapped("Online helper was not found: %s", helper.c_str());
        }
        ImGui::BeginDisabled(child > 0 || !helper_ready);
        if (ImGui::RadioButton("The Hunter's Dream", selected_server == 0)) {
            char* argv[] = {const_cast<char*>("python3"), helper.data(),
                            const_cast<char*>("select-server"), const_cast<char*>("thd"), nullptr};
            posix_spawnp(&child, "python3", nullptr, nullptr, argv, environ);
        }
        ImGui::SameLine();
        if (ImGui::RadioButton("SuperMedo", selected_server == 1)) {
            char* argv[] = {const_cast<char*>("python3"), helper.data(),
                            const_cast<char*>("select-server"), const_cast<char*>("supermedo"), nullptr};
            posix_spawnp(&child, "python3", nullptr, nullptr, argv, environ);
        }
        if (ImGui::Button("Manage online account")) {
            char* argv[] = {const_cast<char*>("python3"), helper.data(),
                            const_cast<char*>("menu"), nullptr};
            posix_spawnp(&child, "python3", nullptr, nullptr, argv, environ);
        }
        ImGui::EndDisabled();
        ImGui::TextUnformatted("Restart from Steam to apply the selected server.");
    }
#endif
    ImGui::SeparatorText(BbSettings::MenuText("Temporal upscaler", "Временной апскейлер"));''')



# Persistent Vela selection in the native controller-navigable settings.
replace_exact('gpu/shim/bbport_overlay.cpp', '#include <spawn.h>', '''#include <spawn.h>
#include <filesystem>
#include <fstream>''')
replace_exact('gpu/shim/bbport_overlay.cpp',
    '    ImGui::SeparatorText(BbSettings::MenuText("Temporal upscaler", "Временной апскейлер"));',
    '''#ifndef __ANDROID__
    if (const char* path = std::getenv("BB_ASPECT_MODE_FILE")) {
        ImGui::SeparatorText("Display aspect ratio");
        static const char* labels[] = {"Auto (display)", "16:9", "4:3", "16:10"};
        static const char* values[] = {"auto", "16:9", "4:3", "16:10"};
        static int selected_aspect = [path]() {
            std::ifstream in(path);
            std::string value;
            in >> value;
            for (int i = 0; i < 4; ++i) if (value == values[i]) return i;
            return 0;
        }();
        static bool aspect_save_failed = false;
        int choice = selected_aspect;
        if (ImGui::Combo("Aspect ratio (next launch)", &choice, labels, 4)) {
            std::error_code ec;
            const std::filesystem::path target(path);
            std::filesystem::create_directories(target.parent_path(), ec);
            const auto temp = target.string() + ".tmp";
            std::ofstream out(temp);
            out << values[choice] << '\\n';
            out.close();
            if (out && !ec) std::filesystem::rename(temp, target, ec);
            aspect_save_failed = !out || bool(ec);
            if (!aspect_save_failed) selected_aspect = choice;
            else std::filesystem::remove(temp, ec);
        }
        const char* active = std::getenv("BB_ASPECT_ACTIVE");
        ImGui::Text("Active aspect: %s", active ? active : "16:9");
        if (aspect_save_failed) ImGui::TextUnformatted("Could not save display preference.");
        ImGui::TextWrapped("Restart from Steam to apply the selected display shape.");
    }
    if (const char* path = std::getenv("BB_VELA_MODE_FILE")) {
        ImGui::SeparatorText("Vela (NPU)");
        static bool enabled = [path]() {
            std::ifstream in(path);
            int mode = 0;
            return (in >> mode) && mode == 1;
        }();
        static bool save_failed = false;
        bool selected = enabled;
        if (ImGui::Checkbox("Enable Vela at next launch", &selected)) {
            std::error_code ec;
            std::filesystem::create_directories(std::filesystem::path(path).parent_path(), ec);
            std::ofstream out(path);
            out << (selected ? 1 : 0) << '\\n';
            out.close();
            save_failed = !out;
            if (!save_failed) enabled = selected;
        }
        ImGui::TextWrapped("Fixed rendering follows the selected aspect ratio; internal GPU upscaling is disabled. External Vela integration required. 4:3 may use GPU upscaling in Vela.");
        ImGui::Text("Current profile: %s", std::getenv("BB_VELA_NATIVE_SURFACE") ? "Vela" : "Standard");
        if (save_failed) ImGui::TextUnformatted("Could not save Vela preference.");
        ImGui::TextUnformatted("Restart from Steam to apply. Explicit launch flags override this setting.");
    }
#endif
    ImGui::SeparatorText(BbSettings::MenuText("Temporal upscaler", "Временной апскейлер"));''')


# Android builds may omit SPIRV-Tools, while the Armada build enables it.
# The upstream compute adapter calls ValidateModule under BB_HAVE_SPIRV_TOOLS;
# include its declaration explicitly, as the shadow adapter already does.
compute = Path(sys.argv[1]) / 'gpu/shadps4/video_core/renderer_vulkan/vk_shader_v2_compute.cpp'
if compute.is_file():
    source = compute.read_text()
    include = '#include "shader/v2/validate.h"'
    if 'GcnV2::ValidateModule(' in source and include not in source:
        anchor = '#include "shader/v2/pipeline.h"'
        if source.count(anchor) != 1:
            raise SystemExit('Unexpected shader v2 validation include context')
        compute.write_text(source.replace(anchor, anchor + '\n' + include, 1))


# Persist the user's frame-rate choice in the graphics overlay. Apply it before
# patch generation and runtime initialization on the next launch.
replace_exact('gpu/shim/bbport_settings.h',
    '    std::atomic<bool> show_fps{false};',
    '    std::atomic<bool> show_fps{false};\n    std::atomic<int> fps_limit{60};')
replace_exact('gpu/shim/bbport_settings.cpp',
    '    } else if (key == "show_fps") {',
    '    } else if (key == "fps_limit") {\n        if (value == "30" || value == "60") v.fps_limit = i;\n    } else if (key == "show_fps") {')
replace_exact('gpu/shim/bbport_settings.cpp',
    '    put("show_fps", flag(v.show_fps));',
    '    put("show_fps", flag(v.show_fps));\n    put("fps_limit", std::to_string(v.fps_limit.load()));')
replace_exact('gpu/shim/bbport_overlay.cpp',
    '    ImGui::SeparatorText(BbSettings::MenuText("Temporal upscaler", "Временной апскейлер"));',
    '''#ifndef __ANDROID__
    ImGui::SeparatorText(BbSettings::MenuText("Frame rate", "Частота кадров"));
    int fps_choice = s.fps_limit.load() == 30 ? 0 : 1;
    const char* fps_options[] = {"30 FPS", "60 FPS"};
    if (ImGui::Combo(BbSettings::MenuText("Game FPS limit", "Лимит FPS игры"), &fps_choice, fps_options, 2)) {
        s.fps_limit = fps_choice == 0 ? 30 : 60;
        dirty = true;
        BbSettings::Save();
    }
    ImGui::TextWrapped("%s", BbSettings::MenuText("Restart the game to apply. Vela frame generation is configured separately.",
                                                "Перезапустите игру для применения. Генерация кадров Vela настраивается отдельно."));
#endif
    ImGui::SeparatorText(BbSettings::MenuText("Temporal upscaler", "Временной апскейлер"));''')
replace_exact('run.sh',
    'fps=${BB_FPS:-uncap}',
    '''saved_fps=""
if [[ -f "$BB_CONFIG" ]]; then
    saved_fps=$(awk -F= '$1 == "fps_limit" && ($2 == "30" || $2 == "60") {v=$2} END {if (v != "") print v}' "$BB_CONFIG")
fi
fps=${BB_FPS:-${saved_fps:-${BB_FPS_DEFAULT:-uncap}}}
export BB_FPS="$fps"''')




# Remove unsupported Lowest model detail. Migrate old selections to Lower.
replace_exact('gpu/shim/bbport_overlay.cpp',
    '''    const char* lods[] = {BbSettings::MenuText("Highest (-2)", "Максимальная (-2)"),
                          BbSettings::MenuText("Game default", "Как в игре"),
                          BbSettings::MenuText("Lower (1)", "Ниже (1)"),
                          BbSettings::MenuText("Lowest (2)", "Минимальная (2)")};
    static constexpr int lod_values[] = {-2, 0, 1, 2};
    int lod_index = 1;
    for (int i = 0; i < 4; ++i) {''',
    '''    const char* lods[] = {BbSettings::MenuText("Highest (-2)", "Максимальная (-2)"),
                          BbSettings::MenuText("Game default", "Как в игре"),
                          BbSettings::MenuText("Lower (1)", "Ниже (1)")};
    static constexpr int lod_values[] = {-2, 0, 1};
    int lod_index = 1;
    for (int i = 0; i < 3; ++i) {''')
replace_exact('gpu/shim/bbport_overlay.cpp',
    '''                          lods[lod_index])) {
        for (int i = 0; i < 4; ++i) {''',
    '''                          lods[lod_index])) {
        for (int i = 0; i < 3; ++i) {''')
replace_exact('gpu/shim/bbport_settings.cpp',
    '        v.model_lod = std::clamp(i, -2, 2);',
    '        v.model_lod = i >= 2 ? 1 : std::clamp(i, -2, 1);')
replace_exact('gpu/shim/bbport_settings.h',
    '    std::atomic<int> model_lod{0}; ///< -2 highest .. 2 lowest, 0 the game\'s',
    '    std::atomic<int> model_lod{0}; ///< -2 highest, 0 game default, 1 lower')
replace_exact('scripts/patches.py',
    """# model_lod: -2 highest, 0 the game's, 1 lower, 2 lowest. 2 leaves what the game draws at full detail (near
# models) alone: 'Model LOD 2 (Lowest)' also draws the ground underfoot from its far model, higher than its collision.
MODEL_LOD={'-2':'Model LOD -2 (Highest)','1':'Model LOD 1 (Lower)','2':'Model LOD 2 (Lowest), near models kept'}""",
    """# Old model_lod=2 settings use Lower.
MODEL_LOD={'-2':'Model LOD -2 (Highest)','1':'Model LOD 1 (Lower)'}""")
replace_exact('scripts/patches.py',
    "    lod=MODEL_LOD.get(settings.get('model_lod','0'))",
    "    lod_value=settings.get('model_lod','0')\n    lod=MODEL_LOD.get('1' if lod_value == '2' else lod_value)")
replace_exact('gpu/shim/bbport_game_menu.cpp',
    'constexpr int LodValues[] = {-2, 0, 1, 2};',
    'constexpr int LodValues[] = {-2, 0, 1};')
replace_exact('gpu/shim/bbport_game_menu.cpp',
    '''    for (int i = 0; i < 4; ++i) {
        if (LodValues[i] == s.model_lod)''',
    '''    for (int i = 0; i < 3; ++i) {
        if (LodValues[i] == s.model_lod)''')
replace_exact('gpu/shim/bbport_game_menu.cpp',
    '''        "After a restart: 0-1 highest, 2-4 game default, 5-7 lower, 8-10 lowest",
        "После перезапуска: 0-1 максимальная, 2-4 как в игре, 5-7 ниже, 8-10 минимальная",
        {AddText("Highest", "Максимальная"), AddText("Game default", "Как в игре"),
         AddText("Lower", "Ниже"), AddText("Lowest", "Минимальная")},''',
    '''        "After a restart: highest, game default, lower",
        "После перезапуска: максимальная, как в игре, ниже",
        {AddText("Highest", "Максимальная"), AddText("Game default", "Как в игре"),
         AddText("Lower", "Ниже")},''')
replace_exact('gpu/shim/bbport_game_menu.cpp',
    'LodValues[std::clamp(values[ModelLod], 0, 3)]',
    'LodValues[std::clamp(values[ModelLod], 0, 2)]')
import re
patch_xml = root / 'patches/Bloodborne.xml'
xml = patch_xml.read_text()
xml, removed = re.subn(r'<Metadata\b[^>]* Name="Model LOD 2 \(Lowest\)[^"]*"[^>]*>.*?</Metadata>',
                       '', xml, flags=re.DOTALL)
if removed != 2:
    raise SystemExit('Unexpected Lowest patch entries: '+str(removed))
patch_xml.write_text(xml)



# A non-16:9 standard session uses fixed guest targets so camera/UI hooks see the
# chosen aspect at startup. Keep the saved GPU preset; Vela supplies its exact
# render/output pair separately. Recompute the fixed scene on in-game restart.
replace_exact('scripts/patches.py',
    '        sizes=scaled_sizes(read_settings(a.settings))',
    '''        settings=read_settings(a.settings)
        if a.output_res:
            settings['output_res']=a.output_res
            if 'BB_UPSCALER' in os.environ:
                settings['upscaler']=os.environ['BB_UPSCALER']
            if 'BB_UPSCALE_PRESET' in os.environ:
                settings['preset']=os.environ['BB_UPSCALE_PRESET']
        sizes=scaled_sizes(settings)''')
replace_exact('run.sh',
    '''if [[ -z ${BB_RENDER_RES:-} ]]; then
    read -r scaled_render scaled_output < <("$PYTHON" scripts/patches.py --print-scaled --settings "$BB_CONFIG") || true
fi''',
    '''if [[ -z ${BB_RENDER_RES:-} ]]; then
    if [[ -n ${BB_ASPECT_OUTPUT:-} ]]; then
        read -r scaled_render scaled_output < <("$PYTHON" scripts/patches.py --print-scaled --settings "$BB_CONFIG" --output-res "$BB_ASPECT_OUTPUT") || true
        if [[ -z ${scaled_output:-} ]]; then
            # TAA is a live-resolution path; use native rendering instead.
            export BB_UPSCALER=off
            scaled_render="$BB_ASPECT_OUTPUT"
            scaled_output="$BB_ASPECT_OUTPUT"
        fi
        export BB_LIVE_RES=0
    else
        read -r scaled_render scaled_output < <("$PYTHON" scripts/patches.py --print-scaled --settings "$BB_CONFIG") || true
    fi
fi''')

# The ARM64 AOT catalog fingerprints the fixed 1280x720 scene template
# (with the 1920x1080 UI). Do not bake arbitrary scene sizes into executable
# bytes: PatchSceneSize supplies BB_RENDER_RES through the compiled native
# immediate hook slots. Keeping the template intact allows the existing
# variant to match at startup, including 4:3 and 16:10 profiles.
replace_exact('scripts/patches.py',
    '        writes+=resolution_writes(a.xml,size,a.app_version,segments,ui)',
    '        writes+=resolution_writes(a.xml,(1280,720),a.app_version,segments,ui)')


# Crash-only context reporting: live ARM64 registers and conservative guest stack candidates.
# Retain the existing AOT ABI; the trace ring is bounded and may be disabled with BB_AOT_TRACE=0.
replace_exact("src/probe.c",
    "    if (bbaot_crash_report) bbaot_crash_report(context);\n    if (gpu_enabled) bbgpu_dump_guest_writes(context);",
    "    /* Capture the actual host registers before the GPU write history. Guest-state\n     * registers may be stale while native AOT units are executing. */\n    {\n        char crash_thread[16] = \"?\";\n        pthread_getname_np(pthread_self(), crash_thread, sizeof(crash_thread));\n        snprintf(line, sizeof(line), \"Crash context: tid=%ld thread=%s signal=%d si_code=%d\\n\",\n                 (long)syscall(SYS_gettid), crash_thread, sig, info->si_code);\n        { ssize_t written_ = write(2, line, strlen(line)); (void)written_; }\n#if defined(__aarch64__) && defined(__linux__)\n        const ucontext_t *uc = (const ucontext_t *)context;\n        snprintf(line, sizeof(line), \"ARM64 fault registers: pc=%#018llx sp=%#018llx pstate=%#018llx\\n\",\n                 (unsigned long long)uc->uc_mcontext.pc, (unsigned long long)uc->uc_mcontext.sp,\n                 (unsigned long long)uc->uc_mcontext.pstate);\n        { ssize_t written_ = write(2, line, strlen(line)); (void)written_; }\n        for (unsigned i = 0; i < 31; ++i) {\n            snprintf(line, sizeof(line), \"ARM64 x%02u=%#018llx\\n\",\n                     i, (unsigned long long)uc->uc_mcontext.regs[i]);\n            { ssize_t written_ = write(2, line, strlen(line)); (void)written_; }\n        }\n#endif\n    }\n    if (bbaot_crash_report) bbaot_crash_report(context);\n    if (gpu_enabled) bbgpu_dump_guest_writes(context);")
replace_exact("cpu/guest_cpu_aot.cpp",
    "    if (E.trace) {\n        const unsigned n = t->trace_n, first = n > Thread::TraceSize ? n - Thread::TraceSize : 0;",
    "    // The guest context is a checkpoint, not a reconstruction of live host registers.\n    // ReadGuest uses process_vm_readv so invalid guest stack addresses cannot fault the reporter.\n    std::fprintf(stderr, \"AOT: image base=%#llx; saved guest registers (may be stale)\\n\",\n                 (unsigned long long)E.base);\n    static const char* names[] = {\"rax\",\"rcx\",\"rdx\",\"rbx\",\"rsp\",\"rbp\",\"rsi\",\"rdi\",\n                                  \"r8\",\"r9\",\"r10\",\"r11\",\"r12\",\"r13\",\"r14\",\"r15\"};\n    for (unsigned i = 0; i < 16; ++i)\n        std::fprintf(stderr, \"AOT: saved %s=%#llx\\n\", names[i], (unsigned long long)t->s->gregs[i]);\n    const uint64_t saved_rsp = t->s->gregs[RSP];\n    const uint64_t top = t->stack_top;\n    if (saved_rsp && !(saved_rsp & 7) && top > saved_rsp) {\n        const unsigned count = static_cast<unsigned>(std::min<uint64_t>(64, (top - saved_rsp) / 8));\n        std::fprintf(stderr, \"AOT: saved guest stack: code-pointer candidates (not a verified backtrace)\\n\");\n        for (unsigned i = 0; i < count; ++i) {\n            const uint64_t a = ReadGuest(saved_rsp + i * 8);\n            if (a && a - E.base < E.text_end)\n                std::fprintf(stderr, \"AOT:   stack+%#x -> guest+%#llx\\n\", i * 8, (unsigned long long)(a - E.base));\n        }\n        uint64_t bp = t->s->gregs[RBP];\n        for (unsigned i = 0; i < 24 && bp >= saved_rsp && !(bp & 7) &&\n             bp < top && top - bp >= 16; ++i) {\n            const uint64_t ret = ReadGuest(bp + 8), next = ReadGuest(bp);\n            if (!ret || ret - E.base >= E.text_end) break;\n            std::fprintf(stderr, \"AOT:   saved frame %u -> guest+%#llx\\n\", i, (unsigned long long)(ret - E.base));\n            if (next <= bp) break;\n            bp = next;\n        }\n    } else {\n        std::fprintf(stderr, \"AOT: saved guest stack unavailable or outside known stack\\n\");\n    }\n    if (E.trace) {\n        const unsigned n = t->trace_n, first = n > Thread::TraceSize ? n - Thread::TraceSize : 0;")
replace_exact("cpu/guest_cpu_aot.cpp",
    "    E.trace = std::getenv(\"BB_AOT_TRACE\") != nullptr;",
    "    // Enable the existing bounded host-transition ring for diagnostic candidates; 0 opts out.\n    const char* trace = std::getenv(\"BB_AOT_TRACE\");\n    E.trace = !trace || std::strcmp(trace, \"0\") != 0;")
